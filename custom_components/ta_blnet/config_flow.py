"""Config flow."""
import logging

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_PASSWORD
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import NumberSelector, NumberSelectorConfig, NumberSelectorMode

from .api import AuthError, BlnetApi
from .const import CONF_FAST, CONF_SLOW, DEFAULT_FAST, DEFAULT_SLOW, DOMAIN

_LOGGER = logging.getLogger(__name__)


class BlnetConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return BlnetOptionsFlow()

    async def _check(self, host: str, password: str) -> str | None:
        """Try to log in; returns an error key or None."""
        api = BlnetApi(host, password, async_get_clientsession(self.hass))
        try:
            await api.fetch_all()
        except AuthError:
            return "invalid_auth"
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Cannot connect to BL-NET at %s", host)
            return "cannot_connect"
        return None

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            await self.async_set_unique_id(host)
            self._abort_if_unique_id_configured()
            if not (error := await self._check(host, user_input[CONF_PASSWORD])):
                return self.async_create_entry(
                    title=f"BL-NET ({host})", data={CONF_HOST: host, CONF_PASSWORD: user_input[CONF_PASSWORD]})
            errors["base"] = error
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({
                vol.Required(CONF_HOST, default="192.168.1.151"): str,
                vol.Required(CONF_PASSWORD): str,
            }),
            errors=errors)

    async def async_step_reauth(self, entry_data) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors = {}
        if user_input is not None:
            if not (error := await self._check(entry.data[CONF_HOST], user_input[CONF_PASSWORD])):
                return self.async_update_reload_and_abort(entry, data_updates=user_input)
            errors["base"] = error
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=vol.Schema({vol.Required(CONF_PASSWORD): str}),
            errors=errors, description_placeholders={"host": entry.data[CONF_HOST]})

    async def async_step_reconfigure(self, user_input=None) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        errors = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            if not (error := await self._check(host, user_input[CONF_PASSWORD])):
                return self.async_update_reload_and_abort(
                    entry, unique_id=host, title=f"BL-NET ({host})",
                    data={CONF_HOST: host, CONF_PASSWORD: user_input[CONF_PASSWORD]})
            errors["base"] = error
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema({
                vol.Required(CONF_HOST, default=entry.data[CONF_HOST]): str,
                vol.Required(CONF_PASSWORD): str,
            }),
            errors=errors)


def _number(minimum: int, maximum: int, unit: str) -> NumberSelector:
    return NumberSelector(NumberSelectorConfig(min=minimum, max=maximum, step=1, unit_of_measurement=unit,
                                               mode=NumberSelectorMode.BOX))


class BlnetOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input=None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data={k: int(v) for k, v in user_input.items()})
        options = self.config_entry.options
        return self.async_show_form(step_id="init", data_schema=vol.Schema({
            vol.Required(CONF_FAST, default=options.get(CONF_FAST, DEFAULT_FAST)): _number(30, 3600, "s"),
            vol.Required(CONF_SLOW, default=options.get(CONF_SLOW, DEFAULT_SLOW)): _number(5, 1440, "min"),
        }))
