from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import asyncio
import unittest

from custom_components.ha_timeseries_storage.capture import CaptureEngine
from custom_components.ha_timeseries_storage.configuration import defaults


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.engine = CaptureEngine()
        self.config = defaults()
        self.config["categories"] = [dict(id="energy", name="Energy", icon="flash", color="#3988ce")]
        self.config["groups"] = [dict(id="profile", name="Profile", icon="timer", color="#3988ce",
                                      category="energy", active=True, mode="change",
                                      seconds=60, minimum=10, threshold=5)]
        self.config["rules"] = [dict(field="entity", value="sensor.power", action="include", group="profile")]
        self.row = dict(entity="sensor.power", labels=[], unit="W", domain="sensor")
        self.engine.configure(self.config, [self.row])
        self.start = datetime(2026, 12, 27, tzinfo=timezone.utc)

    def event(self, state, seconds=0, attrs=None, old="0", old_attrs=None, stamp=None):
        new_state = SimpleNamespace(entity_id="sensor.power", state=state, name="Power",
                                    attributes=attrs or {"unit_of_measurement": "W"},
                                    last_updated=stamp or self.start + timedelta(seconds=seconds))
        old_state = None if old is None else SimpleNamespace(state=old,
                                     attributes=old_attrs or {"unit_of_measurement": "W"})
        return SimpleNamespace(time_fired=stamp or self.start + timedelta(seconds=seconds),
                               data={"entity_id": "sensor.power", "old_state": old_state,
                                     "new_state": new_state})

    def test_profile_accounting_and_recovery(self):
        self.config["groups"][0].update(mode="threshold")
        self.engine.configure(self.config, [self.row])
        for seconds, value in [(0, "10"), (1, "11"), (10, "14"), (11, "10"),
                               (12, "unavailable"), (13, "10"), (9, "90"), (23, "15")]:
            self.engine.process(self.event(value, seconds))
        s = self.engine.snapshot()
        self.assertEqual(s["deferred_reasons"], {"minimum": 1, "threshold": 1,
                                                "unchanged": 1, "late": 1})
        self.assertEqual(s["deferred_profiles"], [{"id": "profile", "name": "Profile", "count": 4}])
        self.assertEqual(s["simulated"], 4)
        self.assertEqual(s["events"], sum(s[k] for k in
            ("filtered", "ignored", "invalid", "deferred", "simulated")))
        self.assertEqual(self.engine.last["sensor.power"]["state"], "15")

    def test_fixed_interval_recovery_and_late_metadata(self):
        self.config["groups"][0].update(mode="fixed")
        self.engine.configure(self.config, [self.row])
        for seconds, value in [(0, "1"), (1, "unknown"), (2, "unknown"), (3, "2"), (63, "2")]:
            self.engine.handle_event(self.event(value, seconds))
        self.engine.handle_event(self.event("8", 5, {"unit_of_measurement": "kW"}))
        self.assertEqual(self.engine.rows["sensor.power"]["unit"], "W")
        self.assertEqual(self.engine.snapshot()["deferred_reasons"], {"interval": 1, "late": 1})
        self.assertEqual(self.engine.stats["simulated"], 4)

    def test_lossless_attributes_and_microsecond_timestamp(self):
        attrs = {"unit_of_measurement": "W", "nested": {"values": [1, "two", None]},
                 "friendly_name": "Power"}
        result = self.engine.process(self.event("12.5", attrs=attrs, old=None,
                                                stamp=self.start + timedelta(microseconds=123456)))
        self.assertEqual(result["attributes"], attrs)
        self.assertEqual(result["raw_fields"], {})
        self.assertEqual(result["time_ns"] % 1_000_000_000, 123456000)
        self.assertEqual(result["measurement"], "W")
        self.assertEqual(result["value"], 12.5)

    def test_change_mode_includes_attribute_only_changes(self):
        first = self.engine.process(self.event("10", old=None))
        second = self.engine.process(self.event("10", seconds=1, old="10", attrs={
            "unit_of_measurement": "W", "extra": {"source": "meter"}}))
        self.assertIsNotNone(first)
        self.assertIsNotNone(second)
        self.assertFalse(second["state_changed"])
        self.assertTrue(second["attributes_changed"])

    def test_threshold_respects_minimum_and_delta(self):
        self.config["groups"][0].update(mode="threshold", minimum=10, threshold=5)
        self.engine.configure(self.config, [self.row])
        self.assertIsNotNone(self.engine.process(self.event("10", old=None)))
        self.assertIsNone(self.engine.process(self.event("12", seconds=5)))
        self.assertIsNone(self.engine.process(self.event("14", seconds=10)))
        accepted = self.engine.process(self.event("15", seconds=10))
        self.assertIsNotNone(accepted)

    def test_unknown_and_unavailable_are_never_filtered_by_threshold(self):
        self.config["groups"][0].update(mode="threshold", minimum=60, threshold=100)
        self.engine.configure(self.config, [self.row])
        self.engine.process(self.event("10", old=None))
        unknown = self.engine.process(self.event("unknown", seconds=1, old="10"))
        unavailable = self.engine.process(self.event("unavailable", seconds=2, old="unknown"))
        self.assertEqual(unknown["state"], "unknown")
        self.assertIsNone(unknown["value"])
        self.assertEqual(unavailable["state"], "unavailable")

    def test_combined_maximum_interval_and_minimum_change(self):
        self.config["groups"][0].update(mode="combined", seconds=30, minimum=10, threshold=5)
        self.engine.configure(self.config, [self.row])
        self.engine.process(self.event("10", old=None))
        self.assertIsNone(self.engine.process(self.event("11", seconds=5)))
        self.assertIsNotNone(self.engine.process(self.event("15", seconds=10)))
        self.assertIsNotNone(self.engine.process(self.event("15", seconds=40)))

    def test_excluded_entity_never_simulates(self):
        self.config["rules"][0].update(action="exclude", group="")
        self.engine.configure(self.config, [self.row])
        self.assertIsNone(self.engine.process(self.event("10", old=None)))
        self.assertEqual(self.engine.snapshot()["filtered"], 1)

    def test_invalid_attribute_tree_is_counted_without_truncation(self):
        result = self.engine.process(self.event("10", old=None, attrs={
            "unit_of_measurement": "W", "invalid": float("nan")}))
        self.assertIsNone(result)
        self.assertEqual(self.engine.snapshot()["invalid"], 1)

    def test_live_unit_change_can_activate_a_metadata_filter(self):
        config = {**self.config, "rules": [
            dict(field="unit", value="W", action="include", group="profile")]}
        self.engine.configure(config, [{**self.row, "unit": "kW"}])

        class Bus:
            def async_listen(self, event_type, callback):
                self.event_type, self.callback = event_type, callback
                return lambda: setattr(self, "stopped", True)

        class States:
            def get(self, entity):
                return SimpleNamespace(entity_id=entity, state="10", name="Power",
                                       attributes={"unit_of_measurement": "kW"})

        class Hass:
            def __init__(self):
                self.loop = asyncio.get_running_loop()
                self.bus = Bus()
                self.states = States()

        async def run():
            hass = Hass()
            self.engine.start(hass)
            self.assertEqual(hass.bus.event_type, "state_changed")
            event = self.event("10", attrs={"unit_of_measurement": "W"},
                               old="10", old_attrs={"unit_of_measurement": "kW"})
            result = self.engine.handle_event(event)
            self.assertIsNotNone(result)
            self.assertEqual(self.engine.rows["sensor.power"]["unit"], "W")
            self.assertEqual(self.engine.results["sensor.power"]["status"], "included")
            self.assertEqual(self.engine.snapshot()["simulated"], 1)
            self.engine.stop()
            self.assertTrue(hass.bus.stopped)

        asyncio.run(run())

    def test_removed_state_is_ignored_not_stored(self):
        event = self.event("10", old=None)
        event.data["new_state"] = None
        self.assertIsNone(self.engine.process(event))
        self.assertEqual(self.engine.snapshot()["ignored"], 1)
        self.assertEqual(self.engine.snapshot()["invalid"], 0)

    def test_unrelated_configuration_save_preserves_sampling_baseline(self):
        self.engine.process(self.event("10", old=None))
        baseline = self.engine.last["sensor.power"]
        changed = {**self.config, "review_days": self.config["review_days"] + 1}
        self.engine.configure(changed, [self.row])
        self.assertIs(self.engine.last["sensor.power"], baseline)
        changed["groups"] = [{**changed["groups"][0], "threshold": 10}]
        self.engine.configure(changed, [self.row])
        self.assertNotIn("sensor.power", self.engine.last)

    def test_projection_separates_time_and_event_driven_profiles(self):
        self.config["groups"][0].update(mode="fixed", seconds=60)
        self.engine.configure(self.config, [self.row])
        projection = self.engine.snapshot()["projection"]
        self.assertEqual(projection["time_based_points_per_day"], 1440)
        self.assertEqual(projection["time_based_points_30d"], 43200)
        self.assertEqual(projection["estimated_bytes"], None)

    def test_fixed_profile_schedules_regular_same_value_samples(self):
        class Bus:
            def async_listen(self, event_type, callback):
                self.event_type, self.callback = event_type, callback
                return lambda: setattr(self, "stopped", True)

        class States:
            def get(self, entity):
                return SimpleNamespace(entity_id=entity, state="10",
                                       attributes={"unit_of_measurement": "W"})

        class Hass:
            def __init__(self):
                self.loop = asyncio.get_running_loop()
                self.bus = Bus()
                self.states = States()

        async def run():
            self.config["groups"][0].update(mode="fixed", seconds=1)
            self.engine.configure(self.config, [self.row])
            hass = Hass()
            self.engine.start(hass)
            self.assertEqual(hass.bus.event_type, "state_changed")
            self.assertEqual(self.engine.snapshot()["simulated"], 1)
            await asyncio.sleep(1.15)
            self.assertGreaterEqual(self.engine.snapshot()["simulated"], 2)
            s = self.engine.snapshot()
            self.assertEqual(s["seed"], 1)
            self.assertGreaterEqual(s["timer"], 1)
            self.assertEqual(s["events"], s["seed"] + s["timer"] + s["live_events"])
            self.engine.stop()
            self.assertTrue(hass.bus.stopped)
            self.assertIsNone(self.engine.hass)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
