"""Config flow."""
import logging

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PASSWORD
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import DOMAIN
from .api import AuthError, BlnetApi

_LOGGER = logging.getLogger(__name__)


class BlnetConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            await self.async_set_unique_id(host)
            self._abort_if_unique_id_configured()
            api = BlnetApi(host, user_input[CONF_PASSWORD], async_get_clientsession(self.hass))
            try:
                await api.fetch_all()
            except AuthError:
                errors["base"] = "invalid_auth"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Cannot connect to BL-NET at %s", host)
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(
                    title=f"BL-NET ({host})",
                    data={CONF_HOST: host, CONF_PASSWORD: user_input[CONF_PASSWORD]})
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required(CONF_HOST, default="192.168.1.151"): str,
                vol.Required(CONF_PASSWORD): str,
            }),
            errors=errors)
