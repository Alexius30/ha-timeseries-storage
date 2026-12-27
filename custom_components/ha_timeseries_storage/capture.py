"""Dry-run HA event capture. This module never persists measurement data."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import math

from .configuration import evaluate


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
        return json.loads(json.dumps(value, ensure_ascii=False, allow_nan=False))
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
    attrs = _attributes(dict(new.attributes))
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
    old_attrs = _attributes(dict(old.attributes)) if old is not None else {}
    return {
        "entity_id": entity_id,
        "time": stamp.isoformat(timespec="microseconds").replace("+00:00", "Z"),
        "time_ns": _epoch_ns(stamp),
        "measurement": measurement,
        "value": value,
        "state": state,
        "attributes": attrs,
        "raw_fields": {"state": state, "attributes": attrs},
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
        self.last = {}
        self.stats = {"events": 0, "eligible": 0, "simulated": 0,
                      "filtered": 0, "deferred": 0, "invalid": 0}

    def configure(self, config, rows, known=None, results=None):
        self.config = deepcopy(config)
        self.rows = {row["entity"]: row for row in rows}
        self.results = results if results is not None else evaluate(config, rows, known)[1]
        self.profiles = {item["id"]: item for item in config["groups"]}
        # Reconfiguration must not carry sampling history across changed rules.
        self.last.clear()

    def process(self, event):
        """Return a simulated measurement or None. No queue or database is touched."""
        self.stats["events"] += 1
        try:
            record = normalize_event(event)
        except CaptureError:
            self.stats["invalid"] += 1
            return None
        if record is None:
            self.stats["invalid"] += 1
            return None
        entity = record["entity_id"]
        result = self.results.get(entity)
        if not result or result["status"] not in ("included", "provisional"):
            self.stats["filtered"] += 1
            return None
        self.stats["eligible"] += 1
        profile = self.profiles.get(result.get("group"))
        mode = profile["mode"] if profile else "fixed"
        seconds = profile["seconds"] if profile else self.config["interval"]
        minimum = profile.get("minimum", 0) if profile else 0
        threshold = profile.get("threshold", 0) if profile else 0
        stamp = datetime.fromisoformat(record["time"].replace("Z", "+00:00"))
        previous = self.last.get(entity)
        force_state = record["state"] in ("unknown", "unavailable")
        changed = (previous is None or record["state"] != previous["state"]
                   or record["attributes"] != previous["attributes"])
        elapsed = (stamp - previous["time"]).total_seconds() if previous else None
        numeric_delta = (abs(record["value"] - previous["value"])
                         if previous and record["value"] is not None
                         and previous["value"] is not None else None)
        if previous is None:
            accepted = True
        elif force_state:
            accepted = True
        elif mode == "change":
            accepted = changed
        elif mode == "threshold":
            accepted = changed and elapsed >= minimum and (
                record["attributes"] != previous["attributes"]
                or numeric_delta is not None and numeric_delta >= threshold)
        elif mode == "combined":
            accepted = (elapsed >= seconds or
                        changed and elapsed >= minimum and
                        (record["attributes"] != previous["attributes"]
                         or numeric_delta is not None and numeric_delta >= threshold))
        else:  # fixed interval: event-triggered samples are admitted only when due.
            accepted = elapsed >= seconds
        if not accepted:
            self.stats["deferred"] += 1
            return None
        record["time"] = stamp
        record["time_ns"] = _epoch_ns(stamp)
        record["group"] = result.get("group") or "@default"
        record["strategy"] = mode
        self.last[entity] = {"time": stamp, "state": record["state"],
                             "value": record["value"], "attributes": record["attributes"]}
        self.stats["simulated"] += 1
        return record

    def snapshot(self):
        return {**self.stats, "entities": len(self.rows),
                "eligible_entities": sum(r["status"] in ("included", "provisional")
                                         for r in self.results.values())}
