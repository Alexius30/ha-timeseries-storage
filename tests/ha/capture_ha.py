"""Integration lifecycle with real HA Core events and synthetic states only."""
from unittest.mock import patch

import pytest
from importlib.util import find_spec

if find_spec("pytest_homeassistant"):
    from pytest_homeassistant.common import MockConfigEntry
else:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    @pytest.fixture(autouse=True)
    def legacy_custom_integrations(enable_custom_integrations):
        """Older HA test helpers require explicit custom component loading."""

    @pytest.fixture(autouse=True)
    def mock_bluetooth_adapters():
        """Legacy helpers patch a removed Bluetooth API unrelated to storage."""

from custom_components.ha_timeseries_storage import DOMAIN
from custom_components.ha_timeseries_storage.api import inventory
from custom_components.ha_timeseries_storage.configuration import defaults


@pytest.mark.asyncio
async def test_capture_lifecycle(hass, tmp_path):
    hass.config.config_dir = str(tmp_path)
    entity = "sensor.test_power"

    async def publish(value, unit):
        hass.states.async_set(entity, str(value), {"unit_of_measurement": unit})
        await hass.async_block_till_done()

    await publish(1, "kW")
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    with patch("asyncpg.connect", side_effect=AssertionError("Unexpected DB connection")) as connect:
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        engine = hass.data[DOMAIN]["capture"]
        config = defaults()
        config["categories"] = [dict(id="energy", name="Energy", icon="flash", color="#3988ce")]
        config["groups"] = [dict(id="power", name="Power", icon="timer", color="#3988ce",
                                 category="energy", active=True, mode="change",
                                 seconds=60, minimum=10, threshold=5)]
        config["rules"] = [dict(field="unit", value="W", action="include", group="power")]
        engine.configure(config, inventory(hass)[0])
        assert entity not in engine.last
        for value in (1000, 1100):
            await publish(value, "W")
            assert engine.last[entity]["value"] == value
        await publish(2, "kW")
        assert entity not in engine.last
        await publish(2000, "W")
        assert engine.last[entity]["value"] == 2000
        assert await hass.config_entries.async_unload(entry.entry_id)
        before = engine.snapshot()
        await publish(2100, "W")
        assert engine.snapshot() == before
        assert await hass.config_entries.async_setup(entry.entry_id)
        assert hass.data[DOMAIN]["capture"] is not engine
        assert await hass.config_entries.async_unload(entry.entry_id)
        connect.assert_not_called()
