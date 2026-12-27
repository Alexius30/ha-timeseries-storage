"""Serialize admin edits and publish settings only after successful storage."""
import asyncio
from collections import deque
from datetime import datetime, timezone
import logging
from uuid import uuid4

from .configuration import import_filters, defaults, evaluate, migrate, snapshot, require

_LOGGER = logging.getLogger(__name__)


CATEGORIES = {key: title for title, keys in {
    "Energie": "power energy current voltage apparent_power reactive_power",
    "Umwelt": "temperature humidity pressure atmospheric_pressure moisture",
    "Batterie": "battery battery_charging",
    "Sicherheit": "door window smoke motion opening safety",
    "Mobilität": "speed distance",
    "Verbrauch": "water gas volume",
    "Diagnose": "signal_strength data_rate frequency",
}.items() for key in keys.split()}


class Preferences:
    def __init__(self, store, version, provider=None):
        self.cache = None
        self.provider = provider
        self.offline = False
        self.new_entities = set()
        self.conflict = False
        self.store = store
        self.version = version
        self.lock = asyncio.Lock()
        self.events = deque(maxlen=100)
        self.data = {"revision": 0, "config": defaults(), "known": None}

    def forward(self, code, level, resolved=False, **details):
        if self.provider is None:
            return
        try:
            core = self.provider()
            if details and isinstance(core,dict) and callable(core.get("logs_v2")):
                self.offline = False
                return core["logs_v2"]("ha_timeseries_storage",code,level,resolved=resolved,**details)
            sink = core.get("logs_v1") if isinstance(core, dict) else None
            if callable(sink):
                result = sink("ha_timeseries_storage", code, level, resolved=resolved)
                self.offline = False
                return result
        except Exception:
            if not self.offline:
                _LOGGER.exception("Zentrale Protokollierung fehlgeschlagen")
        if not self.offline:
            _LOGGER.warning("Logcenter nicht verfügbar, lokales Protokoll aktiv")
        self.offline = True

    def log(self, level, code, message, **details):
        self.forward(code, level, **details)
        if "expected" in details:
            message += f" · Soll {details['expected']} · Ist {details['actual']}"
        levels = ("info", "warning", "error", "critical", "fatal")
        if levels.index(level) < levels.index(self.data["config"]["log_level"]):
            return
        self.events.appendleft({"time": datetime.now(timezone.utc).isoformat(),
                                "level": level, "code": code, "message": message})
        _LOGGER.log(logging.getLevelName(level.upper()), "%s %s", code, message)

    async def request(self, get_inventory, msg):
        async with self.lock:
            data = self.data
            action = msg["action"]
            if action != "read":
                require(msg.get("revision") == data["revision"], "Zwischenzeitlich geändert. Bitte neu laden.")
                require("config" in msg)
            config = data["config"] if action == "read" else migrate(msg["config"])
            if self.cache is None or action in ("read", "save"):
                fresh = get_inventory()
                if self.cache != fresh:
                    self.inventory_id = uuid4().hex
                self.cache = fresh
            rows, names = self.cache
            summary = ""
            if action == "import":
                config, summary = import_filters(config, msg.get("filters"), rows)
            known = data["known"]
            baseline = {k: set(v) for k, v in known.items()} if known is not None else None
            values, results = await asyncio.to_thread(evaluate, config, rows, baseline) if len(rows)>500 else evaluate(config, rows, baseline)
            # Reviewing the initial snapshot changes no status. Later saves
            # only mark direct entity rules as known, which already have hits.
            if baseline is not None:
                new = values["entity"] - baseline.get("entity", set())
                if new - self.new_entities:
                    self.log("info", "entities.new", f"{len(new)} neue Entitäten")
                self.new_entities = new
            conflict = any(r["status"] == "conflict" for r in results.values())
            if conflict and not self.conflict:
                self.log("warning", "config.conflict", "Intervallkonflikt")
            elif not conflict and self.conflict:
                self.forward("config.conflict", "warning", resolved=True)
            self.conflict = conflict
            if action == "save":
                require(not conflict,
                        "Intervallkonflikte vor dem Speichern beheben.")
                next_known = known
                if "reviewed" in msg:
                    require(msg["reviewed"] == snapshot(values), "Bestand hat sich geändert. Erneut prüfen.")
                    require(known is None, "Erstbestand bereits erfasst.")
                    next_known = snapshot(values)
                elif known is not None:
                    for rule in config["rules"]:
                        if rule["field"] != "combined":
                            baseline.setdefault(rule["field"], set()).add(rule["value"])
                    next_known = snapshot(baseline)
                old_plans = data["config"]["plans"]
                for plan in config["plans"]:
                    if plan not in old_plans:
                        require(plan["source"] in values["entity"] | set((known or {}).get("entity", []))
                                and plan["target"] in values["entity"], "Quelle oder Ziel unbekannt.")
                candidate = {"config": config, "revision": data["revision"] + 1, "known": next_known}
                await self.store.async_save(candidate)
                previous = data["config"]
                self.data = data = candidate
                if previous["rules"] != config["rules"] or previous["priority"] != config["priority"]:
                    self.log("info", "filters.changed", "Filter geändert")
                if any(previous[k] != config[k] for k in ("groups", "categories")):
                    self.log("info", "groups.changed", "Speichergruppen geändert")
                self.forward("config.failed", "error", resolved=True)
                self.log("info", "config.saved", f"Konfiguration {data['revision']} gespeichert.")

            if action in ("preview", "save"):
                self.forward("config.invalid", "warning", resolved=True)
            response = {**data, "summary": summary, "config": config, "results": results,
                        "events": list(self.events), "version": self.version,
                        "inventory_id": self.inventory_id}
            if action != "read" and msg.get("inventory_id") == self.inventory_id:
                if action == "preview":
                    response.pop("known")
            else:
                response.update(categories=CATEGORIES, rows=rows, names=names, inventory=snapshot(values))
            return response
