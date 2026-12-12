"""Output mode (AUTO / HAND EIN / HAND AUS, or AUTO / HAND for mixers and analog outputs)."""
from homeassistant.components.select import SelectEntity

from . import BlnetEntity, iter_items


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    async_add_entities(BlnetMode(c, node, idx, item) for node, idx, item in iter_items(c, "outputs")
                       if (node, item["ctrl"]) in c.api.options)


class BlnetMode(BlnetEntity, SelectEntity):
    _attr_icon = "mdi:tune-variant"

    def __init__(self, coordinator, node, idx, item):
        super().__init__(coordinator, node, f"out_{idx}_mode", f"A{idx} {item['name']} mode")
        self._idx, self._ctrl = idx, item["ctrl"]
        self._attr_options = list(coordinator.api.options[(node, self._ctrl)][1])

    @property
    def current_option(self):
        item = self.coordinator.data.get(self.node, {}).get("outputs", {}).get(self._idx)
        if item is None:
            return None
        # digital outputs: options AUS/EIN/AUTO, page shows AUTO/x or HAND/x
        for value in (item["mode"], item["state"]):
            if value in self._attr_options:
                return value
        return None

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.set_output(self.node, self._ctrl, option)
