"""Diagnostics."""
from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD


async def async_get_config_entry_diagnostics(hass, entry) -> dict:
    rt = entry.runtime_data
    return {"entry": async_redact_data(dict(entry.data), {CONF_PASSWORD}), "options": dict(entry.options),
            "catalog": rt.catalog, "fast": rt.fast.data, "slow": rt.slow.data}
