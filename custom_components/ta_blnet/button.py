"""Maintenance buttons."""
from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory

from . import node_device_info


async def async_setup_entry(hass, entry, async_add_entities):
    rt = entry.runtime_data
    node = min(rt.fast.data)  # the controller itself
    info = node_device_info(entry.entry_id, node, rt.fast.data[node]["type"])
    async_add_entities([
        BlnetButton(entry.entry_id, info, "rescan", "mdi:radar", rt.async_rescan),
        BlnetButton(entry.entry_id, info, "refresh", "mdi:refresh", rt.slow.async_request_refresh)])


class BlnetButton(ButtonEntity):
    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, entry_id, device_info, key, icon, action):
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_icon = icon
        self._attr_device_info = device_info
        self._action = action

    async def async_press(self) -> None:
        await self._action()
