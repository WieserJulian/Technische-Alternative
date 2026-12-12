"""Digital output state (EIN/AUS) and on/off items of catalog pages."""
from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.const import EntityCategory

from . import BlnetEntity, PageEntity, async_setup_pages, iter_items


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data.fast
    async_add_entities(BlnetOutput(c, node, idx, item) for node, idx, item in iter_items(c, "outputs")
                       if item["kind"] == "digital")
    async_setup_pages(entry, async_add_entities,
                      lambda c, rt, node, pid, item: None if item["param"] or item["kind"] not in ("state", "check")
                      else PageBinarySensor(c, rt, node, pid, item))


class BlnetOutput(BlnetEntity, BinarySensorEntity):
    def __init__(self, coordinator, node, idx, item):
        super().__init__(coordinator, node, f"out_{idx}", f"A{idx} {item['name']}")
        self._idx = idx

    @property
    def is_on(self):
        item = self.coordinator.data.get(self.node, {}).get("outputs", {}).get(self._idx)
        return None if item is None else item["state"] == "EIN"


class PageBinarySensor(PageEntity, BinarySensorEntity):
    def __init__(self, coordinator, rt, node, pid, item):
        super().__init__(coordinator, rt, node, pid, item)
        if not coordinator.fast:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
            self._attr_entity_registry_enabled_default = False

    @property
    def is_on(self):
        item = self._item
        return None if item is None else item["text"].lower() in ("ein", "ja", "on")
