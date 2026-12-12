"""Digital output state (EIN/AUS)."""
from homeassistant.components.binary_sensor import BinarySensorEntity

from . import BlnetEntity, iter_items


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    async_add_entities(BlnetOutput(c, node, idx, item) for node, idx, item in iter_items(c, "outputs")
                       if item["kind"] == "digital")


class BlnetOutput(BlnetEntity, BinarySensorEntity):
    def __init__(self, coordinator, node, idx, item):
        super().__init__(coordinator, node, f"out_{idx}", f"A{idx} {item['name']}")
        self._idx = idx

    @property
    def is_on(self):
        item = self.coordinator.data.get(self.node, {}).get("outputs", {}).get(self._idx)
        return None if item is None else item["state"] == "EIN"
