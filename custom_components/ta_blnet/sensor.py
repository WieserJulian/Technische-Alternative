"""Input values, CAN monitor values, analog outputs and mixer state."""
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass

from . import BlnetEntity, iter_items

DEVICE_CLASS = {"°C": SensorDeviceClass.TEMPERATURE, "V": SensorDeviceClass.VOLTAGE}


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data
    entities = [BlnetSensor(c, node, "inputs", idx, item) for node, idx, item in iter_items(c, "inputs")]
    entities += [BlnetSensor(c, node, "outputs", idx, item) for node, idx, item in iter_items(c, "outputs")
                 if item["kind"] != "digital"]
    async_add_entities(entities)


class BlnetSensor(BlnetEntity, SensorEntity):
    def __init__(self, coordinator, node, kind, idx, item):
        key = f"in_{idx}" if kind == "inputs" else f"out_{idx}_value"
        prefix = "E" if kind == "inputs" else "A"  # TA naming: Eingang / Ausgang
        super().__init__(coordinator, node, key, f"{prefix}{idx} {item['name']}")
        self._kind, self._idx = kind, idx
        self._numeric = isinstance(item["value"], float)
        if self._numeric:
            self._attr_native_unit_of_measurement = item["unit"]
            self._attr_device_class = DEVICE_CLASS.get(item["unit"])
            self._attr_state_class = SensorStateClass.MEASUREMENT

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
