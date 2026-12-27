"""Admin-only metadata inventory and atomic local preferences."""
import logging
import asyncio
from copy import deepcopy
from .database import CheckError, probe
from .capture import CaptureEngine
from .configuration import evaluate

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er, label_registry as lr
from homeassistant.helpers.storage import Store
from homeassistant.loader import async_get_integration

from . import DOMAIN
from .preferences import Preferences

_LOGGER = logging.getLogger(__name__)


def inventory(hass):
    entities = er.async_get(hass).entities
    devices = dr.async_get(hass).devices
    labels = lr.async_get(hass).labels
    rows = []
    for state in hass.states.async_all():
        entry = entities.get(state.entity_id)
        device_id = entry.device_id if entry else None
        device = devices.get(device_id) if device_id else None
        unit = state.attributes.get("unit_of_measurement")
        rows.append({"entity": state.entity_id, "name": state.name,
                     "domain": state.domain, "area": (entry.area_id if entry else None) or (device.area_id if device else None),
                     "device_class": state.attributes.get("device_class"), "state_class": state.attributes.get("state_class"),
                     "device": device_id, "integration": entry.platform if entry else None,
                     "unit": unit if isinstance(unit, str) and unit.strip() else None,
                     "labels": sorted(set(entry.labels if entry else ()) |
                                      set(device.labels if device else ()))})
    return rows, {"area": {k: v.name for k,v in ar.async_get(hass).areas.items()}, "device": {k: v.name_by_user or v.name or k for k, v in devices.items()},
                  "label": {k: v.name for k, v in labels.items()}}


@websocket_api.websocket_command({
    vol.Required("type"): DOMAIN + "/configuration",
    vol.Required("action"): vol.In(["read", "preview", "save", "import"]), vol.Optional("filters"): dict,
    vol.Optional("inventory_id"): str, vol.Optional("revision"): int, vol.Optional("config"): dict, vol.Optional("reviewed"): dict,
})
@websocket_api.async_response
async def configuration(hass, connection, msg):
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administratorrechte erforderlich.")
        return
    prefs = hass.data[DOMAIN].get("preferences")
    if prefs is None:
        connection.send_error(msg["id"], "unavailable", "Integration nicht aktiv.")
        return
    try:
        result = await prefs.request(lambda: inventory(hass), msg)
        if msg["action"] in ("read", "save"):
            capture = hass.data[DOMAIN].get("capture")
            if capture is not None:
                capture.configure(result["config"], result.get("rows", list(capture.rows.values())),
                                  result.get("known"), result.get("results"))
    except ValueError as exc:
        prefs.log("warning", "config.invalid", str(exc))
        connection.send_error(msg["id"], "invalid_config", str(exc))
    except Exception:
        _LOGGER.exception("Konfigurationszugriff fehlgeschlagen")
        prefs.log("error", "config.failed", "Zugriff fehlgeschlagen.")

        connection.send_error(msg["id"], "failed", "Zugriff fehlgeschlagen. HA-Protokoll prüfen.")
    else:
        runtime = hass.data[DOMAIN]
        entry = runtime.get("entry")
        if runtime.get("preferences") is not prefs or entry is None:
            connection.send_error(msg["id"], "unavailable", "Integration neu geladen.")
            return
        capture = runtime.get("capture")
        connection.send_result(msg["id"], {**result,
            "history_configured": bool(entry.data.get("password")),
            "capture": capture.snapshot() if capture is not None else None})


@websocket_api.websocket_command({vol.Required("type"): DOMAIN + "/ui_failure"})
@websocket_api.async_response
async def ui_failure(hass, connection, msg):
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administratorrechte erforderlich.")
        return
    prefs = hass.data[DOMAIN].get("preferences")
    if prefs and hass.loop.time() >= getattr(prefs, "next_report", 0):
        prefs.next_report = hass.loop.time() + 60
        prefs.log("error", "ui.failed", "Darstellung fehlgeschlagen")
    connection.send_result(msg["id"])


async def setup(hass):
    state = hass.data[DOMAIN]
    if not state.get("registered"):
        websocket_api.async_register_command(hass, configuration)
        websocket_api.async_register_command(hass, ui_failure)
        websocket_api.async_register_command(hass, history_probe)
        state["registered"] = True
    version = str((await async_get_integration(hass, DOMAIN)).version)
    prefs = Preferences(Store(hass, 1, DOMAIN + ".preferences"), version,
                        lambda: hass.data.get("ha_ui_core_alexius30"))
    try:
        saved = await prefs.store.async_load()
        if saved is not None:
            from .configuration import migrate, evaluate
            saved["config"] = migrate(saved["config"])
            evaluate(saved["config"], [], None)
            prefs.data = saved
    except Exception:
        prefs.log("fatal", "startup.failed", "Start abgebrochen, gespeicherte Einstellungen unverändert")
        raise
    state["preferences"] = prefs
    rows, _ = inventory(hass)
    known = prefs.data["known"]
    known = {key: set(values) for key, values in known.items()} if known is not None else None
    _, results = await asyncio.to_thread(evaluate, prefs.data["config"], rows, known) if len(rows) > 500 else evaluate(
        prefs.data["config"], rows, known)
    capture = CaptureEngine()
    capture.configure(prefs.data["config"], rows, known, results)
    capture.start(hass)
    state["capture"] = capture

    refresh_task = None
    refresh_pending = False
    def invalidate(event):
        nonlocal refresh_task, refresh_pending
        prefs.cache = None
        refresh_pending = True
        if refresh_task is not None and not refresh_task.done():
            return
        async def refresh():
            nonlocal refresh_pending
            while refresh_pending:
                refresh_pending = False
                await asyncio.sleep(0)
                fresh_rows, _ = inventory(hass)
                revision = prefs.data["revision"]
                config = deepcopy(prefs.data["config"])
                known_snapshot = prefs.data["known"]
                current_known = ({key: set(values) for key, values in known_snapshot.items()}
                                 if known_snapshot is not None else None)
                _, fresh_results = await asyncio.to_thread(
                    evaluate, config, fresh_rows, current_known)
                if state.get("preferences") is not prefs or state.get("capture") is not capture:
                    return
                if prefs.data["revision"] != revision:
                    refresh_pending = True
                    continue
                capture.configure(config, fresh_rows, current_known, fresh_results)
        refresh_task = hass.async_create_task(refresh())

    from homeassistant.core import callback
    invalidate = callback(invalidate)
    def stop_refresh():
        if refresh_task is not None:
            refresh_task.cancel()
    state["listeners"] = [capture.stop, stop_refresh] + [
        hass.bus.async_listen(event, invalidate) for event in
        ("entity_registry_updated","device_registry_updated","area_registry_updated","label_registry_updated")]
    prefs.forward("startup.failed", "fatal", resolved=True)
    prefs.log("info", "storage.started", "Timeseries gestartet")


@websocket_api.websocket_command({vol.Required("type"): DOMAIN + "/history_probe"})
@websocket_api.async_response
async def history_probe(hass, connection, msg):
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administratorrechte erforderlich.")
        return
    runtime = hass.data[DOMAIN]
    entry = runtime.get("entry")
    prefs = runtime.get("preferences")
    lock = runtime.setdefault("probe_lock", asyncio.Lock())
    if not entry or prefs is None or lock.locked():
        connection.send_error(msg["id"], "busy", "Prüfung derzeit nicht möglich.")
        return
    async with lock:
        try:
            result = await probe(entry.data)
        except CheckError as exc:
            connection.send_error(msg["id"], str(exc), "Leseprüfung fehlgeschlagen.")
        else:
            if runtime.get("entry") is entry and runtime.get("preferences") is prefs:
                connection.send_result(msg["id"], result)
            else:
                connection.send_error(msg["id"], "unavailable", "Integration neu geladen.")
