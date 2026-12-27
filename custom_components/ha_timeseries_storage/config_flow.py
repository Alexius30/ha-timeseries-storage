"""Configure optional read access via the native HA reconfiguration flow."""
import voluptuous as vol
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType
from .database import HOST, TLS_MODES, CheckError, probe
from homeassistant.config_entries import ConfigFlow

from . import DOMAIN


class StorageFlow(ConfigFlow, domain=DOMAIN):
    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is None:
            return self.async_show_form(step_id="user")
        return self.async_create_entry(title="HA Timeseries Storage", data={})

    async def async_step_reconfigure(self, user_input=None):
        entry = self._get_reconfigure_entry()
        errors = {}
        if user_input is not None:
            manager = self.hass.data.get(DOMAIN, {}).get("trial")
            if manager and (manager.writer or manager.lock.locked() or (
                    manager.meta and (not user_input["enabled"] or
                    [user_input["host"], user_input["port"]] != manager.meta["target"]))):
                return self.async_abort(reason="trial_pending")
            if not user_input["enabled"]:
                return self.async_update_reload_and_abort(entry, data={})
            settings = {**user_input, "host": user_input["host"].strip()}
            settings["ca_file"] = settings.get("ca_file", "").strip()
            try:
                from .trial import configured, connect
                if settings.get("trial_writer") or settings.get("trial_cleaner"):
                    if not configured(settings):
                        raise CheckError("trial")
                    for clean in (False, True):
                        conn = await connect(settings, clean)
                        conn.terminate()
                elif manager and manager.meta:
                    raise CheckError("trial")
                await probe(settings)
            except CheckError as exc:
                errors["base"] = str(exc)
            except Exception:
                errors["base"] = "trial"
            else:
                if manager and (manager.writer or manager.lock.locked() or manager.closed or
                                (manager.meta and (not configured(settings) or
                                 [settings["host"], settings["port"]] != manager.meta["target"]))):
                    return self.async_abort(reason="trial_pending")
                return self.async_update_reload_and_abort(entry, data=settings)
        data = user_input or entry.data
        return self.async_show_form(
            step_id="reconfigure", errors=errors,
            data_schema=vol.Schema({
                vol.Required("enabled", default=data.get("enabled", bool(data.get("password")))): bool,
                vol.Required("host", default=data.get("host", HOST)): vol.All(
                    str, vol.Match(r"^[A-Za-z0-9][A-Za-z0-9.-]*$")),
                vol.Required("port", default=data.get("port", 5432)): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=65535)),
                vol.Required("ssl", default=data.get("ssl", "prefer")):
                    vol.In(TLS_MODES),
                vol.Optional("ca_file", description={"suggested_value": data.get("ca_file", "")}): str,
                vol.Optional("trial_writer"): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
                vol.Optional("trial_cleaner"): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
                vol.Optional("password"): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
            }))
