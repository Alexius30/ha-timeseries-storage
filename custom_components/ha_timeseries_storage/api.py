"""Admin-only metadata inventory and atomic local preferences."""
import logging
from time import perf_counter
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, callback
import asyncio
from .database import CheckError, probe
from .trial import TrialManager
from .capture import CaptureEngine, BATCH
from .configuration import evaluate

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er, label_registry as lr
from homeassistant.helpers.storage import Store
from homeassistant.loader import async_get_integration

from . import DOMAIN
from .preferences import Preferences

_LOGGER = logging.getLogger(__name__)


def _rows(hass):
    entities = er.async_get(hass).entities
    devices = dr.async_get(hass)
    for state in hass.states.async_all():
        entry = entities.get(state.entity_id)
        device_id = entry.device_id if entry else None
        device = devices.async_get(device_id) if device_id else None
        unit = state.attributes.get("unit_of_measurement")
        yield {"entity": state.entity_id, "name": state.name,
                     "domain": state.domain, "area": (entry.area_id if entry else None) or (device.area_id if device else None),
                     "device_class": state.attributes.get("device_class"), "state_class": state.attributes.get("state_class"),
                     "device": device_id, "integration": entry.platform if entry else None,
                     "unit": unit if isinstance(unit, str) and unit.strip() else None,
                     "labels": sorted(set(entry.labels if entry else ()) |
                                      set(device.labels if device else ()))}


def inventory(hass):
    labels = lr.async_get(hass).labels
    devices = dr.async_get(hass).devices
    return list(_rows(hass)), {"area": {k: v.name for k,v in ar.async_get(hass).areas.items()}, "device": {v.id: v.name_by_user or v.name or v.id for v in devices},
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
        if msg["action"] in ("read", "save") and hass.data[DOMAIN].get("preferences") is prefs:
            capture = hass.data[DOMAIN].get("capture")
            if capture is not None:
                capture.configure(result["config"], result.get("rows", capture.rows.values()),
                                  result.get("known"), result.get("results"))
    except ValueError as exc:
        prefs.log("warning", "config.invalid", str(exc), expected="Gültige Konfiguration",actual=str(exc))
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
            "trial": runtime["trial"].status() if runtime.get("trial") else None,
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


@websocket_api.websocket_command({vol.Required("type"): DOMAIN + "/capture_status"})
@callback
def capture_status(hass, connection, msg):
    """Read counters without refreshing inventory or changing sampling policy."""
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administratorrechte erforderlich.")
        return
    capture = hass.data.get(DOMAIN, {}).get("capture")
    if capture is None or capture.hass is None:
        connection.send_error(msg["id"], "unavailable", "Erfassung nicht verfügbar.")
        return
    connection.send_result(msg["id"], capture.snapshot())


@websocket_api.websocket_command({
    vol.Required("type"): DOMAIN + "/trial",
    vol.Required("action"): vol.In(["start", "status", "stop", "review", "delete"]),
    vol.Optional("run"): str, vol.Optional("token"): str,
    vol.Optional("confirm"): bool,
})
@websocket_api.async_response
async def trial_command(hass, connection, msg):
    if not connection.user.is_admin:
        connection.send_error(msg["id"], "unauthorized", "Administratorrechte erforderlich.")
        return
    manager = hass.data[DOMAIN].get("trial")
    if not manager or (msg["action"] in ("start", "delete") and not msg.get("confirm")):
        connection.send_error(msg["id"], "unavailable", "Freigabe oder Integration fehlt.")
        return
    try:
        result = await manager.command(msg["action"], msg.get("run", ""), msg.get("token", ""))
    except Exception as exc:
        hass.data[DOMAIN]["preferences"].log("error","trial.failed","Testaktion fehlgeschlagen",
            subject=msg["action"],expected="Aktion erfolgreich",actual=type(exc).__name__)
        connection.send_error(msg["id"], "trial_failed",
                              "Testaktion fehlgeschlagen. Status, Testzugänge und Berechtigungen prüfen.")
    else:
        hass.data[DOMAIN]["preferences"].forward("trial.failed","error",resolved=True,subject=msg["action"])
        connection.send_result(msg["id"], result)


async def setup(hass):
    state = hass.data[DOMAIN]
    if not state.get("registered"):
        websocket_api.async_register_command(hass, configuration)
        websocket_api.async_register_command(hass, ui_failure)
        websocket_api.async_register_command(hass, history_probe)
        websocket_api.async_register_command(hass, capture_status)
        websocket_api.async_register_command(hass, trial_command)
        state["registered"] = True
    version = str((await async_get_integration(hass, DOMAIN)).version)
    prefs = Preferences(Store(hass, 1, DOMAIN + ".preferences"), version,
                        lambda: hass.data.get("ha_ui_core_alexius30"))
    try:
        saved = await prefs.store.async_load()
        if saved is not None:
            from .configuration import migrate
            saved["config"] = migrate(saved["config"])
            evaluate(saved["config"], [], None)
            prefs.data = saved
    except Exception:
        prefs.log("fatal", "startup.failed", "Start abgebrochen, gespeicherte Einstellungen unverändert")
        raise
    state["preferences"] = prefs
    capture = CaptureEngine()
    state["capture"] = capture
    refresh_task = None
    refresh_pending = False
    ready = False

    async def rebuild():
        started = perf_counter()
        rows = []
        for row in _rows(hass):
            rows.append(row)
            if len(rows) % BATCH == 0:
                await asyncio.sleep(0)
        collected = perf_counter()
        revision = prefs.data["revision"]
        config = prefs.data["config"]
        known = prefs.data["known"]
        known = {key: set(values) for key, values in known.items()} if known is not None else None
        _, results = await hass.async_add_executor_job(evaluate, config, rows, known)
        evaluated = perf_counter()
        if state.get("capture") is not capture or revision != prefs.data["revision"]:
            return
        capture.configure(config, rows, known, results)
        capture.start(hass)
        _LOGGER.debug("Capture entities=%d inventory=%.1f ms filters=%.1f ms setup=%.1f ms",
                      len(rows), (collected-started)*1000, (evaluated-collected)*1000,
                      (perf_counter()-evaluated)*1000)

    @callback
    def invalidate(event):
        nonlocal refresh_task, refresh_pending
        prefs.cache = None
        refresh_pending = True
        if not ready or (refresh_task is not None and not refresh_task.done()):
            return
        refresh_task = hass.async_create_task(refresh())

    async def refresh():
        nonlocal refresh_pending
        while refresh_pending:
            # Merge bursts across event loop turns, with bounded latency.
            await asyncio.sleep(1)
            refresh_pending = False
            await rebuild()

    @callback
    def on_started(event):
        nonlocal ready
        ready = True
        invalidate(event)

    def stop_refresh():
        nonlocal ready
        ready = False
        if refresh_task is not None:
            refresh_task.cancel()

    listeners = state["listeners"] = [capture.stop, stop_refresh] + [
        hass.bus.async_listen(event, invalidate) for event in
        ("entity_registry_updated","device_registry_updated","area_registry_updated","label_registry_updated")]
    try:
        await rebuild()
    except BaseException:
        for stop in listeners:
            stop()
        state.pop("capture", None)
        state.pop("preferences", None)
        raise
    if hass.state is CoreState.running:
        ready = True
        if refresh_pending:
            invalidate(None)
    else:
        listeners.append(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, on_started))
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
            prefs.log("error","db.connection","Leseprüfung fehlgeschlagen",subject="ha_history",
                      expected="Lesetest erfolgreich",actual=str(exc))
            connection.send_error(msg["id"], str(exc), "Leseprüfung fehlgeschlagen.")
        else:
            if runtime.get("entry") is entry and runtime.get("preferences") is prefs:
                prefs.forward("db.connection","error",resolved=True,subject="ha_history")
                connection.send_result(msg["id"], result)
            else:
                connection.send_error(msg["id"], "unavailable", "Integration neu geladen.")
