"""Input values, CAN monitor values, analog outputs, mixer state and numeric/text items of catalog pages."""
from homeassistant.components.sensor import SensorDeviceClass as DC, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory

from . import BlnetEntity, PageEntity, async_setup_pages, iter_items
from .const import TEXT_GROUPS

# BL-NET unit -> (device class, HA unit). Anything else (K, %, l/h ...) stays a plain unit.
UNITS = {"°C": (DC.TEMPERATURE, "°C"), "V": (DC.VOLTAGE, "V"), "kW": (DC.POWER, "kW"), "kWh": (DC.ENERGY, "kWh"),
         "h": (DC.DURATION, "h"), "Std": (DC.DURATION, "h"), "Min": (DC.DURATION, "min"), "Sek": (DC.DURATION, "s")}


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data.fast
    entities = [BlnetSensor(c, node, "inputs", idx, item) for node, idx, item in iter_items(c, "inputs")]
    entities += [BlnetSensor(c, node, "outputs", idx, item) for node, idx, item in iter_items(c, "outputs")
                 if item["kind"] != "digital"]
    async_add_entities(entities)
    async_setup_pages(entry, async_add_entities,
                      lambda c, rt, node, pid, item: None if item["param"] or item["kind"] not in ("number", "text")
                      else PageSensor(c, rt, node, pid, item))


def set_unit(entity: SensorEntity, unit: str | None) -> None:
    device_class, entity._attr_native_unit_of_measurement = UNITS.get(unit, (None, unit))
    entity._attr_device_class = device_class
    entity._attr_state_class = (SensorStateClass.TOTAL_INCREASING if device_class == DC.ENERGY
                                else SensorStateClass.MEASUREMENT)


class BlnetSensor(BlnetEntity, SensorEntity):
    def __init__(self, coordinator, node, kind, idx, item):
        key = f"in_{idx}" if kind == "inputs" else f"out_{idx}_value"
        prefix = "E" if kind == "inputs" else "A"  # TA naming: Eingang / Ausgang
        super().__init__(coordinator, node, key, f"{prefix}{idx} {item['name']}")
        self._kind, self._idx = kind, idx
        self._numeric = isinstance(item["value"], float)
        if self._numeric:
            set_unit(self, item["unit"])

    @property
    def _item(self):
        return self.coordinator.data.get(self.node, {}).get(self._kind, {}).get(self._idx)

    @property
    def available(self):
        return super().available and self._item is not None

    @property
    def native_value(self):
        item = self._item
        if item is None:
            return None
        if self._kind == "outputs" and not self._numeric:
            return item["state"]
        value = item["value"]
        return value if not self._numeric or isinstance(value, float) else None


class PageSensor(PageEntity, SensorEntity):
    """Numbers on fast pages are plain sensors; text and slow-page values are opt-in diagnostics."""

    def __init__(self, coordinator, rt, node, pid, item):
        super().__init__(coordinator, rt, node, pid, item)
        self._numeric = item["kind"] == "number"
        if self._numeric:
            set_unit(self, item["unit"])
            enabled = coordinator.fast
        else:
            self._attr_icon = "mdi:text"
            enabled = self.group in TEXT_GROUPS
        self._attr_entity_registry_enabled_default = enabled
        if not self._numeric or not coordinator.fast:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self):
        item = self._item
        if item is None:
            return None
        return item["value"] if self._numeric else item["text"]
