import unittest

from custom_components.ha_timeseries_storage.rules import Selection


class RulesTest(unittest.TestCase):
    def test_inventory(self):
        self.assertEqual(Selection().decide("sensor.a"), "unselected")
        self.assertEqual(Selection().decide("sensor.a", new=True), "provisional")

    def test_selectors(self):
        for item in [("entity", "sensor.a"), ("device", "d"), ("label", "pv"),
                     ("integration", "mqtt"), ("unit", "W")]:
            rules = Selection(frozenset({item}))
            self.assertEqual(rules.decide("sensor.a", device="d", integration="mqtt",
                                          labels=["home", "pv"], unit="W"), "included")

    def test_exclusion(self):
        rules = Selection(frozenset({("entity", "sensor.a")}), frozenset({("unit", "dBm")}))
        self.assertEqual(rules.decide("sensor.a", unit="dBm", new=True), "excluded")
        self.assertEqual(rules.decide("sensor.b", unit="dBm", new=True), "excluded")

    def test_invalid(self):
        with self.assertRaises(ValueError):
            Selection(exclude=frozenset({("typo", "W")}))
