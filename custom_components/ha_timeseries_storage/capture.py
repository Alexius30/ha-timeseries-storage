"""Dry-run HA event capture. This module never persists measurement data."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import logging
from time import perf_counter
import hashlib
import json
import math

from .configuration import evaluate, prepare

_LOGGER = logging.getLogger(__name__)
BATCH = 64


class CaptureError(ValueError):
    """An event cannot be represented without losing information."""


def _utc(value):
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise CaptureError("timestamp")
    return value.astimezone(timezone.utc)


def _epoch_ns(value):
    delta = _utc(value) - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return (delta.days * 86400 + delta.seconds) * 1_000_000_000 + delta.microseconds * 1000


def _attributes(value):
    if not isinstance(value, dict):
        raise CaptureError("attributes")
    try:
        # Validate the complete tree; never truncate or silently discard fields.
        return json.loads(json.dumps(value, ensure_ascii=True, allow_nan=False))
    except (TypeError, ValueError, RecursionError):
        raise CaptureError("attributes") from None


def normalize_event(event):
    """Convert a HA state_changed event into the lossless writer-neutral shape."""
    data = getattr(event, "data", None)
    if not isinstance(data, dict):
        raise CaptureError("event")
    entity_id = data.get("entity_id")
    new = data.get("new_state")
    if not isinstance(entity_id, str) or new is None:
        return None
    if getattr(new, "entity_id", entity_id) != entity_id:
        raise CaptureError("entity")
    stamp = _utc(getattr(event, "time_fired", None) or getattr(new, "last_updated", None))
    try:
        attrs = _attributes(dict(new.attributes))
    except (TypeError, ValueError):
        raise CaptureError("attributes") from None
    state = str(new.state)
    unit = attrs.get("unit_of_measurement")
    measurement = unit.strip() if isinstance(unit, str) and unit.strip() else "state"
    try:
        value = float(state)
        if not math.isfinite(value):
            value = None
    except (TypeError, ValueError):
        value = None
    old = data.get("old_state")
    try:
        old_attrs = attrs if old is new else (_attributes(dict(old.attributes)) if old is not None else {})
    except (TypeError, ValueError):
        raise CaptureError("attributes") from None
    return {
        "entity_id": entity_id,
        "time": stamp.isoformat(timespec="microseconds").replace("+00:00", "Z"),
        "time_ns": _epoch_ns(stamp),
        "measurement": measurement,
        "value": value,
        "state": state,
        "attributes": attrs,
        "raw_fields": {},
        "state_changed": old is None or str(old.state) != state,
        "attributes_changed": old is None or old_attrs != attrs,
    }


class CaptureEngine:
    """Central filter and sampling-policy simulator; deliberately memory-only."""

    def __init__(self):
        self.config = None
        self.rows = {}
        self.results = {}
        self.profiles = {}
        self.known = None
        self.last = {}
        self.hass = None
        self._unsubscribe = None
        self._timer = None
        self._seed_handle = None
        self._pending = {}
        self._deadline = None
        self._retry = {}
        self._due_handle = None
        self.last_live = None
        self.live_events = 0
        self.on_sample = None
        self.last_sample = None
        self.reasons = {}
        self.by_profile = {}
        self.stats = {"events": 0, "seed": 0, "timer": 0, "eligible": 0, "simulated": 0,
                      "filtered": 0, "deferred": 0, "ignored": 0, "invalid": 0}

    @staticmethod
    def _policy(result, profiles, config):
        if not result or result.get("status") not in ("included", "provisional"):
            return None
        profile = profiles.get(result.get("group"))
        if profile:
            return (profile["id"], profile["mode"], profile["seconds"],
                    profile.get("minimum", 0), profile.get("threshold", 0))
        return ("@default", "fixed", config["interval"], 0, 0)

    def configure(self, config, rows, known=None, results=None):
        previous_results, previous_profiles, previous_config = self.results, self.profiles, self.config
        if config != self.config:
            self.config = deepcopy(config)
            self._prepared = prepare(self.config)
        self.rows = {row["entity"]: row for row in rows}
        self.known = ({key: set(values) for key, values in known.items()}
                      if known is not None else None)
        self.results = results if results is not None else evaluate(
            self.config, list(self.rows.values()), self.known)[1]
        self.profiles = {item["id"]: item for item in self.config["groups"]}
        changed = set()
        for entity in set(previous_results) | set(self.results):
            old = self._policy(previous_results.get(entity), previous_profiles,
                               previous_config or self.config)
            new = self._policy(self.results.get(entity), self.profiles, self.config)
            if old != new:
                changed.add(entity)
                self._retry.pop(entity, None)
                self.last.pop(entity, None)
        if self.hass is not None:
            self._sync_listener()
            self._seed(changed)
            self._schedule()

    def start(self, hass):
        """Subscribe only while at least one entity is eligible for simulation."""
        if self.hass is not None:
            return
        started = perf_counter()
        self.hass = hass
        self._sync_listener()
        _LOGGER.debug("Listener registration %.2f ms", (perf_counter()-started)*1000)
        self._seed()
        self._schedule()

    def _sync_listener(self):
        eligible = any(result.get("status") in ("included", "provisional")
                       for result in self.results.values())
        metadata_watch = any(
            rule["field"] in ("unit", "device_class", "state_class") or
            rule["field"] == "combined" and any(
                key in ("unit", "device_class", "state_class")
                for key, _ in json.loads(rule["value"]))
            for rule in self.config["rules"])
        watch = eligible or metadata_watch
        if watch and self._unsubscribe is None:
            self._unsubscribe = self.hass.bus.async_listen("state_changed", self._async_event)
        elif not watch and self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None

    async def _async_event(self, event):
        """Keep timer and subscription changes on the HA event loop."""
        if self.hass is not None:
            self.live_events += 1
            self.last_live = event.time_fired
            self.handle_event(event)

    def stop(self):
        if self._seed_handle is not None:
            self._seed_handle.cancel()
            self._seed_handle = None
        if self._due_handle is not None:
            self._due_handle.cancel()
            self._due_handle = None
        self._pending.clear()
        self._deadline = None
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None
        self.hass = None

    def _seed(self, only=None):
        if self.hass is None:
            return
        for entity in self.results if only is None else only:
            if self.results.get(entity, {}).get("status") in ("included", "provisional"):
                self._pending[entity] = None
            else:
                self._pending.pop(entity, None)
        if self._pending and self._seed_handle is None:
            self._seed_start = perf_counter()
            self._seed_batch()

    def _seed_batch(self):
        from types import SimpleNamespace
        self._seed_handle = None
        for _ in range(min(BATCH, len(self._pending))):
            entity, _ = self._pending.popitem()
            state = self.hass.states.get(entity)
            if state is not None:
                self.stats["seed"] += 1
                self.handle_event(SimpleNamespace(time_fired=datetime.now(timezone.utc), data={
                    "entity_id": entity, "old_state": None, "new_state": state}))
        if self._pending:
            self._seed_handle = self.hass.loop.call_soon(self._seed_batch)
        else:
            _LOGGER.debug("Seed completed in %.2f ms", (perf_counter()-self._seed_start)*1000)

    def _refresh_metadata(self, event):
        data = getattr(event, "data", {})
        entity = data.get("entity_id") if isinstance(data, dict) else None
        state = data.get("new_state") if isinstance(data, dict) else None
        row = self.rows.get(entity)
        if row is None or state is None:
            return False
        attrs = state.attributes
        unit = attrs.get("unit_of_measurement")
        updates = {
            "unit": unit.strip() if isinstance(unit, str) and unit.strip() else None,
            "device_class": attrs.get("device_class"),
            "state_class": attrs.get("state_class"),
            "name": getattr(state, "name", row.get("name")),
        }
        changed_fields = {key for key, value in updates.items() if row.get(key) != value}
        if not changed_fields:
            return False
        updated = {**row, **updates}
        self.rows[entity] = updated
        if changed_fields & {"unit", "device_class", "state_class"}:
            previous = self.results.get(entity)
            _, result = evaluate(self.config, [updated], self.known, prepared=self._prepared)
            current = result[entity]
            self.results[entity] = current
            if self._policy(previous, self.profiles, self.config) != self._policy(
                    current, self.profiles, self.config):
                self._retry.pop(entity, None)
                self.last.pop(entity, None)
                self._sync_listener()
        return True

    def handle_event(self, event):
        self._pending.pop(event.data.get("entity_id"), None)
        previous = self.last.get(event.data.get("entity_id"))
        stamp = getattr(event, "time_fired", None)
        if not previous or (isinstance(stamp, datetime) and stamp.tzinfo and stamp >= previous["time"]):
            self._refresh_metadata(event)
        return self._accept(event)

    def _accept(self, event):
        record = self.process(event)
        if self.hass and record and record["strategy"] in ("fixed", "combined"):
            profile = self.profiles.get(record["group"])
            seconds = profile["seconds"] if profile else self.config["interval"]
            self._arm(record["time"] + timedelta(seconds=seconds))
        return record

    def _schedule(self):
        if self.hass is None:
            return
        if self._due_handle is not None:
            return
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        due = []
        for entity, result in self.results.items():
            previous = self.last.get(entity)
            if previous is None or result.get("status") not in ("included", "provisional"):
                continue
            profile = self.profiles.get(result.get("group"))
            mode = profile["mode"] if profile else "fixed"
            if mode in ("fixed", "combined"):
                seconds = profile["seconds"] if profile else self.config["interval"]
                due.append(self._retry.get(entity, previous["time"] + timedelta(seconds=seconds)))
        self._deadline = None
        if due:
            self._arm(min(due))

    def _arm(self, deadline):
        # A postponed deadline can safely wake early. Recheck it when the timer fires.
        if self._due_handle is not None:
            return
        if self._timer is not None:
            if deadline >= self._deadline:
                return
            self._timer.cancel()
        self._deadline = deadline
        delay = max(0.05, (deadline - datetime.now(timezone.utc)).total_seconds())
        self._timer = self.hass.loop.call_later(delay, self._on_due)

    def _on_due(self):
        self._timer = None
        if self.hass is None:
            return
        self._due_batch(iter(self.results))

    def _due_batch(self, entities):
        from types import SimpleNamespace
        self._due_handle = None
        now = datetime.now(timezone.utc)
        for _ in range(BATCH):
            entity = next(entities, None)
            if entity is None:
                self._schedule()
                return
            result = self.results.get(entity)
            if result is None:
                continue
            previous = self.last.get(entity)
            if previous is None or result.get("status") not in ("included", "provisional"):
                continue
            profile = self.profiles.get(result.get("group"))
            mode = profile["mode"] if profile else "fixed"
            if mode not in ("fixed", "combined"):
                continue
            seconds = profile["seconds"] if profile else self.config["interval"]
            if now < self._retry.get(entity, previous["time"] + timedelta(seconds=seconds)):
                continue
            state = self.hass.states.get(entity)
            if state is None:
                self._retry.pop(entity, None)
                self.last.pop(entity, None)
                continue
            self.stats["timer"] += 1
            self.process(SimpleNamespace(time_fired=now, data={
                "entity_id": entity, "old_state": state, "new_state": state}))
            if self.last.get(entity) is previous:
                # Retain the last valid baseline without spinning on invalid attributes.
                self._retry[entity] = now + timedelta(seconds=seconds)
        self._due_handle = self.hass.loop.call_soon(self._due_batch, entities)

    def _defer(self, profile, reason):
        self.stats["deferred"] += 1
        self.reasons[reason] = self.reasons.get(reason, 0) + 1
        key = profile["id"] if profile else "@default"
        if key not in self.by_profile and len(self.by_profile) >= 128:
            key = "@other"
        self.by_profile[key] = self.by_profile.get(key, 0) + 1

    def process(self, event):
        """Return a simulated measurement or None. No queue or database is touched."""
        self.stats["events"] += 1
        data = getattr(event, "data", None)
        if not isinstance(data, dict):
            self.stats["invalid"] += 1
            return None
        if data.get("new_state") is None:
            self.stats["ignored"] += 1
            return None
        entity = data.get("entity_id")
        if not isinstance(entity, str):
            self.stats["invalid"] += 1
            return None
        result = self.results.get(entity)
        if not result or result["status"] not in ("included", "provisional"):
            self.stats["filtered"] += 1
            return None
        try:
            record = normalize_event(event)
        except CaptureError:
            self.stats["invalid"] += 1
            return None
        if record is None:
            self.stats["invalid"] += 1
            return None
        self.stats["eligible"] += 1
        profile = self.profiles.get(result.get("group"))
        mode = profile["mode"] if profile else "fixed"
        seconds = profile["seconds"] if profile else self.config["interval"]
        minimum = profile.get("minimum", 0) if profile else 0
        threshold = profile.get("threshold", 0) if profile else 0
        stamp = datetime.fromisoformat(record["time"].replace("Z", "+00:00"))
        previous = self.last.get(entity)
        missing = ("unknown", "unavailable")
        force_state = previous and record["state"] != previous["state"] and (
            record["state"] in missing or previous["state"] in missing)
        elapsed = (stamp - previous["time"]).total_seconds() if previous else None
        if previous and elapsed < 0:
            return self._defer(profile, "late")
        if previous and mode == "fixed" and not force_state and elapsed < seconds:
            return self._defer(profile, "interval")
        attrs_hash = None if mode == "fixed" else hashlib.sha256(json.dumps(record["attributes"], sort_keys=True, ensure_ascii=True,
                                                allow_nan=False, separators=(",", ":")).encode()).hexdigest()
        changed = (previous is None or record["state"] != previous["state"]
                   or attrs_hash != previous["attributes_hash"])
        numeric_delta = (abs(record["value"] - previous["value"])
                         if previous and record["value"] is not None
                         and previous["value"] is not None else None)
        due = previous and mode in ("fixed", "combined") and elapsed >= seconds
        if previous and not force_state and not due:
            if not changed:
                return self._defer(profile, "unchanged")
            if mode in ("threshold", "combined"):
                if elapsed < minimum:
                    return self._defer(profile, "minimum")
                if attrs_hash == previous["attributes_hash"]:
                    if numeric_delta is None:
                        return self._defer(profile, "non_numeric")
                    if numeric_delta < threshold:
                        return self._defer(profile, "threshold")
        record["time"] = stamp
        record["time_ns"] = _epoch_ns(stamp)
        record["group"] = result.get("group") or "@default"
        record["strategy"] = mode
        self._retry.pop(entity, None)
        self.last[entity] = {"time": stamp, "state": record["state"],
                             "value": record["value"], "attributes_hash": attrs_hash}
        self.last_sample = stamp
        self.stats["simulated"] += 1
        if self.on_sample is not None:
            self.on_sample(record)
        return record

    def snapshot(self):
        points_per_day = 0.0
        event_driven = 0
        for entity, result in self.results.items():
            if result["status"] not in ("included", "provisional"):
                continue
            profile = self.profiles.get(result.get("group"))
            mode = profile["mode"] if profile else "fixed"
            if mode in ("fixed", "combined"):
                seconds = profile["seconds"] if profile else self.config["interval"]
                points_per_day += 86400 / seconds
            else:
                event_driven += 1
        return {"listening": self._unsubscribe is not None, "pending": len(self._pending),
                "live_events": self.live_events,
                "last_live": self.last_live.isoformat() if self.last_live else None,
                "last_sample": self.last_sample.isoformat() if self.last_sample else None,
                "deferred_reasons": self.reasons.copy(),
                "deferred_profiles": [
                    {"id": key, "name": self.profiles.get(key, {}).get("name"), "count": count}
                    for key, count in self.by_profile.items()],
                **self.stats, "entities": len(self.rows),
                "eligible_entities": sum(r["status"] in ("included", "provisional")
                                         for r in self.results.values()),
                "projection": {"time_based_points_per_day": round(points_per_day, 2),
                               "time_based_points_30d": round(points_per_day * 30),
                               "event_driven_entities": event_driven,
                               "estimated_bytes": None}}
