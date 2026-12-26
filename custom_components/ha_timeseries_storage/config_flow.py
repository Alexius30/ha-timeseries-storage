"""Single preview instance."""
from homeassistant.config_entries import ConfigFlow

from . import DOMAIN


class StorageFlow(ConfigFlow, domain=DOMAIN):
    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is None:
            return self.async_show_form(step_id="user")
        return self.async_create_entry(title="HA Timeseries Storage", data={})
