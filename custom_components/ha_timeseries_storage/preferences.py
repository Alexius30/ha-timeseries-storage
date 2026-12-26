"""Serialize admin edits and publish settings only after successful storage."""
import asyncio
from collections import deque
from datetime import datetime, timezone
import logging

from .configuration import defaults, evaluate, migrate, snapshot, require

_LOGGER = logging.getLogger(__name__)


class Preferences:
    def __init__(self, store, version, provider=None):
        self.provider = provider
        self.store = store
        self.version = version
        self.lock = asyncio.Lock()
        self.events = deque(maxlen=100)
        self.data = {"revision": 0, "config": defaults(), "known": None}

    def forward(self, code, level, resolved=False):
        if self.provider is None:
            return
        try:
            core = self.provider()
            sink = core.get("logs_v1") if isinstance(core, dict) else None
            if callable(sink):
                sink("ha_timeseries_storage", code, level, resolved=resolved)
        except Exception:
            # Optional sink failures must not change the result of a store transaction.
            return

    def log(self, level, code, message):
        self.forward(code, level)
        if logging.getLevelName(level.upper()) < logging.getLevelName(self.data["config"]["log_level"].upper()):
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
            rows, names = get_inventory()
            known = data["known"]
            baseline = {k: set(v) for k, v in known.items()} if known is not None else None
            values, results = evaluate(config, rows, baseline)
            if action == "save":
                require(not any(r["status"] == "conflict" for r in results.values()),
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
                self.data = data = candidate
                self.forward("config.failed", "error", resolved=True)
                self.log("info", "config.saved", f"Konfiguration {data['revision']} gespeichert.")
                if next_known is not known:
                    _, results = evaluate(config, rows, {k: set(v) for k, v in next_known.items()})
            if action in ("preview", "save"):
                self.forward("config.invalid", "warning", resolved=True)
            return {**data, "config": config, "rows": rows, "names": names, "inventory": snapshot(values),
                    "results": results, "events": list(self.events), "version": self.version}
