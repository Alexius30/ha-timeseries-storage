"""Preview only. No database or Recorder access."""

DOMAIN = "ha_timeseries_storage"


async def async_setup_entry(hass, entry):
    return True


async def async_unload_entry(hass, entry):
    return True
