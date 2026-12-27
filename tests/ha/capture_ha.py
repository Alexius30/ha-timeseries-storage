"""Integration lifecycle with real HA Core events and synthetic states only."""
from importlib.util import find_spec
from unittest.mock import patch

import pytest

if find_spec("pytest_homeassistant"):
    from pytest_homeassistant.common import MockConfigEntry
else:
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    @pytest.fixture(autouse=True)
    def legacy_custom_integrations(enable_custom_integrations):
        """Older HA test helpers require explicit custom component loading."""


from custom_components.ha_timeseries_storage import DOMAIN
from custom_components.ha_timeseries_storage.api import inventory
from custom_components.ha_timeseries_storage.configuration import defaults


@pytest.fixture(autouse=True)
def mock_bluetooth_adapters():
    """Both helper versions patch a removed Bluetooth API unrelated to storage."""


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
        assert hass.services.has_service(DOMAIN, "stop_trial")
        await hass.services.async_call(DOMAIN, "stop_trial", {}, blocking=True)
        assert engine.on_sample is None
        config = defaults()
        config["categories"] = [dict(id="energy", name="Energy", icon="flash", color="#3988ce")]
        config["groups"] = [dict(id="power", name="Power", icon="timer", color="#3988ce",
                                 category="energy", active=True, mode="change",
                                 seconds=60, minimum=10, threshold=5)]
        config["rules"] = [dict(field="unit", value="W", action="include", group="power")]
        engine.configure(config, inventory(hass)[0])
        assert entity not in engine.last
        initial = engine.snapshot()
        assert initial["listening"]
        for value in (1000, 1100):
            await publish(value, "W")
            assert engine.last[entity]["value"] == value
        live = engine.snapshot()
        assert live["live_events"] >= initial["live_events"] + 2
        assert live["last_live"] and live["last_sample"]
        await publish(2, "kW")
        assert entity not in engine.last
        await publish(2000, "W")
        assert engine.last[entity]["value"] == 2000
        assert await hass.config_entries.async_unload(entry.entry_id)
        assert not hass.services.has_service(DOMAIN, "stop_trial")
        before = engine.snapshot()
        await publish(2100, "W")
        assert engine.snapshot() == before
        assert await hass.config_entries.async_setup(entry.entry_id)
        assert hass.data[DOMAIN]["capture"] is not engine
        assert await hass.config_entries.async_unload(entry.entry_id)
        connect.assert_not_called()


@pytest.mark.asyncio
async def test_large_startup(hass, tmp_path):
    """Run on both HA versions. Check work bounds rather than runner speed."""
    import asyncio
    from time import perf_counter
    from custom_components.ha_timeseries_storage.capture import BATCH, CaptureEngine

    hass.config.config_dir = str(tmp_path)
    ids = [f"sensor.load_{i}" for i in range(3000)]
    set_ids = set(ids)
    for entity in ids:
        hass.states.async_set(entity, "1")
    await hass.async_block_till_done()
    config = defaults()
    config["rules"] = [dict(field="domain", value="sensor", action="include", group="")]
    engine = CaptureEngine()
    engine.configure(config, [r for r in inventory(hass)[0] if r["entity"] in set_ids])
    try:
        started = perf_counter()
        engine.start(hass)
        assert len(engine.last) == BATCH
        assert engine.snapshot()["pending"] == len(ids) - BATCH
        assert engine.snapshot()["live_events"] == 0
        pending = next(iter(engine._pending))
        hass.states.async_set(pending, "2")
        await hass.async_block_till_done()
        for _ in range(len(ids) // BATCH + 1):
            if not engine._pending:
                break
            await asyncio.sleep(0)
        assert len(engine.last) == len(ids)
        assert engine.last[pending]["state"] == "2"
        assert engine.stats["simulated"] == len(ids)
        seeded = perf_counter()
        with patch.object(engine, "_schedule", wraps=engine._schedule) as schedule:
            for entity in ids[:500]:
                hass.states.async_set(entity, "unavailable")
            await hass.async_block_till_done()
            schedule.assert_not_called()
        assert engine.stats["simulated"] == len(ids) + 500
        print(f"Seed {seeded-started:.3f}s, burst {perf_counter()-seeded:.3f}s")
    finally:
        engine.stop()
    engine = CaptureEngine()
    engine.configure(config, inventory(hass)[0])
    engine.start(hass)
    engine.stop()
    before = engine.snapshot()
    await asyncio.sleep(0)
    assert engine.snapshot() == before
    assert not engine._pending and engine._timer is None


@pytest.mark.asyncio
async def test_registry_burst_waits_for_start(hass, tmp_path):
    from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
    from custom_components.ha_timeseries_storage import api

    hass.config.config_dir = str(tmp_path)
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    with patch.object(api, "_rows", wraps=api._rows) as rows:
        with patch.object(api, "CoreState") as states:
            states.running = object()
            assert await hass.config_entries.async_setup(entry.entry_id)
            for _ in range(100):
                hass.bus.async_fire("area_registry_updated", {"action": "update", "area_id": "test"})
            await hass.async_block_till_done()
            assert rows.call_count == 1
        hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
        await hass.async_block_till_done()
        assert rows.call_count == 2
        assert await hass.config_entries.async_unload(entry.entry_id)
