"""Technische Alternative BL-NET integration."""
from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity, DataUpdateCoordinator, UpdateFailed)

from .api import BlnetApi

DOMAIN = "ta_blnet"
PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.SELECT]
_LOGGER = logging.getLogger(__name__)

type BlnetConfigEntry = ConfigEntry["BlnetCoordinator"]


class BlnetCoordinator(DataUpdateCoordinator[dict]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN,
                         update_interval=timedelta(seconds=60))
        self.api = BlnetApi(entry.data[CONF_HOST], entry.data[CONF_PASSWORD],
                            async_get_clientsession(hass))

    async def _async_update_data(self) -> dict:
        try:
            return await self.api.fetch_all()
        except Exception as err:  # aiohttp / timeout / denied page / wrong password
            raise UpdateFailed(err) from err

    async def set_output(self, node: int, ctrl: str, label: str) -> None:
        await self.api.set_output(node, ctrl, label)
        await self.async_request_refresh()


class BlnetEntity(CoordinatorEntity[BlnetCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator: BlnetCoordinator, node: int, key: str, name: str) -> None:
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self.node = node
        self._attr_unique_id = f"{entry_id}_{node}_{key}"
        self._attr_name = name
        ntype = coordinator.data[node]["type"]
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry_id}_{node}")},
            name=f"{ntype} (CAN {node})", model=ntype,
            manufacturer="Technische Alternative")


def iter_items(coordinator: BlnetCoordinator, kind: str):
    """Yield (node, idx, item) for 'inputs' or 'outputs' of every node."""
    for node, nd in coordinator.data.items():
        for idx, item in nd[kind].items():
            yield node, idx, item


async def async_setup_entry(hass: HomeAssistant, entry: BlnetConfigEntry) -> bool:
    coordinator = BlnetCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BlnetConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
