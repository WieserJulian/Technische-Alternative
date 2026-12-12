"""Output mode (AUTO / HAND EIN / HAND AUS, or AUTO / HAND for mixers and analog outputs) and controller parameters."""
from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory

from . import BlnetEntity, PageEntity, async_setup_pages, iter_items
from .const import SELECT_GROUPS


async def async_setup_entry(hass, entry, async_add_entities):
    c = entry.runtime_data.fast
    async_add_entities(BlnetMode(c, node, idx, item) for node, idx, item in iter_items(c, "outputs")
                       if (node, item["ctrl"]) in c.api.options)
    async_setup_pages(entry, async_add_entities,
                      lambda c, rt, node, pid, item: PageSelect(c, rt, node, pid, item) if item["param"] else None)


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


def _norm(text: str) -> str:
    """"12." == "12" == "012"; case and spacing do not matter."""
    text = " ".join(text.split()).lower().rstrip(".")
    return (text.lstrip("0") or "0") if text.isdigit() else text


class PageSelect(PageEntity, SelectEntity):
    """An editable controller parameter. The allowed values are read from the controller lazily (only for
    enabled entities) and cached in the catalog store; until then the only option is the current value."""
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:tune-variant"

    def __init__(self, coordinator, rt, node, pid, item):
        super().__init__(coordinator, rt, node, pid, item)
        self.param = item["param"]
        self._okey = f"{node}:{self.param}"
        self._labels = list(rt.catalog["options"].get(self._okey, ["", {}])[1])
        self._attr_entity_registry_enabled_default = self.group in SELECT_GROUPS

    @property
    def options(self) -> list[str]:
        item = self._item
        return self._labels or ([item["text"]] if item else [])

    @property
    def current_option(self):
        item = self._item
        if item is None:
            return None
        wanted = {_norm(item["text"])}
        if item["text"].isdigit() and int(item["text"]) >= 2000:  # years: page "2026", option "026" (offset 2000)
            wanted.add(_norm(str(int(item["text"]) - 2000)))
        return next((o for o in self.options if _norm(o) in wanted), None)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if not self._labels:
            self.rt.queue.put_nowait(self)

    def set_options(self, field: str, opts: dict) -> None:
        self.rt.catalog["options"][self._okey] = [field, opts]
        self.rt.store.async_delay_save(lambda: self.rt.catalog, 10)
        self._labels = list(opts)
        self.async_write_ha_state()

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.write(self.node, self.pid, self.param, option)
