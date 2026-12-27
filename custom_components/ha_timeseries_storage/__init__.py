"""Admin configuration panel. The public static directory contains only code and example data."""
from pathlib import Path


DOMAIN = "ha_timeseries_storage"
PANEL = "alexius30-timeseries"
STATIC = "/ha-timeseries-storage-preview"


async def async_setup_entry(hass, entry):
    from homeassistant.components import frontend
    from homeassistant.components.http import StaticPathConfig
    from homeassistant.loader import IntegrationNotFound, async_get_integration

    try:
        core = (await async_get_integration(hass, "ha_ui_core_alexius30")).version
    except IntegrationNotFound:
        core = "missing"

    if DOMAIN not in hass.data:
        await hass.http.async_register_static_paths([
            StaticPathConfig(STATIC, str(Path(__file__).parent / "www"), False)
        ])
        hass.data[DOMAIN] = {}
    from .api import setup
    await setup(hass)
    hass.data[DOMAIN]["entry"] = entry
    version = hass.data[DOMAIN]["preferences"].version
    frontend.async_register_built_in_panel(
        hass, component_name="custom", frontend_url_path=PANEL,
        sidebar_title="Timeseries Storage", sidebar_icon="mdi:database-outline",
        require_admin=True,
        config={"_panel_custom": {
            "name": "ha-storage-preview", "embed_iframe": False,
            "trust_external": False, "module_url": f"{STATIC}/preview.js?v={version}&core={core}",
            "handle_safe_area": False,
        }},
    )
    return True


async def async_unload_entry(hass, entry):
    from homeassistant.components import frontend

    for stop in hass.data[DOMAIN].pop("listeners", []):
        stop()
    hass.data[DOMAIN].pop("preferences", None)
    hass.data[DOMAIN].pop("capture", None)
    hass.data[DOMAIN].pop("entry", None)
    frontend.async_remove_panel(hass, PANEL, warn_if_unknown=False)
    return True
