"""Technische Alternative BL-NET integration."""
import asyncio
from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity, DataUpdateCoordinator, UpdateFailed)

from .api import AuthError, BlnetApi
from .const import CONF_FAST, CONF_SLOW, DEFAULT_FAST, DEFAULT_SLOW, DOMAIN, SKIP_GROUPS

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.SELECT, Platform.BUTTON]
_LOGGER = logging.getLogger(__name__)

type BlnetConfigEntry = ConfigEntry["BlnetRuntime"]


class BlnetCoordinator(DataUpdateCoordinator[dict]):
    """data = {node: {"type", "inputs", "outputs", "pages": {pid: parse_page()}}}.

    The fast coordinator also reads inputs/outputs; the slow one only catalog pages.
    """

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: BlnetApi, fast: bool,
                 pages: list[tuple[str, str]]) -> None:
        interval = (timedelta(seconds=entry.options.get(CONF_FAST, DEFAULT_FAST)) if fast
                    else timedelta(minutes=entry.options.get(CONF_SLOW, DEFAULT_SLOW)))
        super().__init__(hass, _LOGGER, config_entry=entry, name=f"{DOMAIN} {'fast' if fast else 'slow'}",
                         update_interval=interval)
        self.api, self.fast, self.pages = api, fast, pages
        self.data = {}  # slow pages arrive in the background, entities must cope with "no data yet"

    async def _async_update_data(self) -> dict:
        try:
            data = await self.api.fetch_all() if self.fast else {}
            pages = await self.api.fetch_pages(self.pages) if self.pages else {}
        except AuthError as err:
            raise ConfigEntryAuthFailed from err
        except Exception as err:  # aiohttp / timeout / denied page
            raise UpdateFailed(err) from err
        data = data or {int(node): {} for node in pages}
        for node, nd in data.items():  # a page the controller skipped this time keeps its last values
            nd["pages"] = {**self.data.get(node, {}).get("pages", {}), **pages.get(str(node), {})}
        return data

    async def _call(self, what: str, coro):
        try:
            return await coro
        except Exception as err:  # noqa: BLE001
            raise HomeAssistantError(f"{what} failed: {err}") from err

    async def set_output(self, node: int, ctrl: str, label: str) -> None:
        await self._call("Setting output", self.api.set_output(node, ctrl, label))
        await self.async_request_refresh()

    async def write(self, node: int, pid: str, param: str, label: str) -> None:
        """Write a parameter and show the re-read page right away."""
        page = await self._call("Writing parameter", self.api.write(node, pid, param, label))
        self.data[node]["pages"][pid] = page
        self.async_set_updated_data(self.data)


def catalog_pages(catalog: dict | None, fast: bool) -> list[tuple[str, str]]:
    return [(node, pid) for node, nd in (catalog or {}).get("nodes", {}).items()
            for pid, page in nd["pages"].items() if page["group"] not in SKIP_GROUPS and page["fast"] == fast]


class BlnetRuntime:
    """Everything a config entry owns: api, catalog store, both coordinators, option-fetch queue."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, catalog: dict | None, store: Store) -> None:
        self.hass, self.entry, self.store, self.catalog = hass, entry, store, catalog
        self.api = BlnetApi(entry.data[CONF_HOST], entry.data[CONF_PASSWORD], async_get_clientsession(hass))
        self.fast = BlnetCoordinator(hass, entry, self.api, True, catalog_pages(catalog, True))
        self.slow = BlnetCoordinator(hass, entry, self.api, False, catalog_pages(catalog, False))
        self.queue: asyncio.Queue = asyncio.Queue()

    async def async_rescan(self) -> None:
        """Crawl the controller again, keep known select options, save and reload."""
        old = (self.catalog or {}).get("options", {})
        try:
            catalog = await self.api.discover()
        except Exception as err:  # noqa: BLE001
            raise HomeAssistantError(f"Scanning the controller failed: {err}") from err
        catalog["options"] = old
        await self.store.async_save(catalog)
        self.hass.config_entries.async_schedule_reload(self.entry.entry_id)

    async def async_first_scan(self) -> None:
        try:
            await self.async_rescan()
        except HomeAssistantError as err:
            _LOGGER.warning("%s; press 'Rescan controller' to retry", err)

    async def async_option_worker(self) -> None:
        """Read the options of everything queued so far in ONE login (the BL-NET has a single global session)."""
        while True:
            batch = [await self.queue.get()]
            await asyncio.sleep(0)  # let the entities that are being added right now queue up too
            while not self.queue.empty():
                batch.append(self.queue.get_nowait())
            try:
                found = await self.api.get_options_many([(e.node, e.param) for e in batch])
            except Exception as err:  # noqa: BLE001 - retried after the next restart/reload
                _LOGGER.warning("Cannot read select options: %s", err)
                continue
            for entity in batch:
                if opts := found.get((entity.node, entity.param)):
                    entity.set_options(*opts)


def node_device_info(entry_id: str, node, ntype: str) -> DeviceInfo:
    return DeviceInfo(identifiers={(DOMAIN, f"{entry_id}_{node}")}, name=f"{ntype} (CAN {node})",
                      model=ntype, manufacturer="Technische Alternative")


class BlnetEntity(CoordinatorEntity[BlnetCoordinator]):
    """Input / output / monitor entities."""
    _attr_has_entity_name = True

    def __init__(self, coordinator: BlnetCoordinator, node: int, key: str, name: str) -> None:
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self.node = node
        self._attr_unique_id = f"{entry_id}_{node}_{key}"
        self._attr_name = name
        self._attr_device_info = node_device_info(entry_id, node, coordinator.data[node]["type"])


def iter_items(coordinator: BlnetCoordinator, kind: str):
    """Yield (node, idx, item) for 'inputs' or 'outputs' of every node."""
    for node, nd in coordinator.data.items():
        for idx, item in nd[kind].items():
            yield node, idx, item


def page_device(entry_id: str, node: int, node_info: dict, pid: str) -> DeviceInfo:
    """Function pages (580Exx), their detail pages (59xxxx/5Axxxx) and time programs (580Fxx) share one
    device per function (matched by the function number in the last two digits)."""
    group = node_info["pages"][pid]["group"]
    fpid = pid if group == "function" else f"580E{pid[4:6]}" if group in ("function_detail", "time_program") else None
    fpage = node_info["pages"].get(fpid)
    if not fpage or fpage["group"] != "function":
        return node_device_info(entry_id, node, node_info["type"])
    title = fpage["header"].strip().title()
    return DeviceInfo(
        identifiers={(DOMAIN, f"{entry_id}_{node}_{fpid}")}, via_device=(DOMAIN, f"{entry_id}_{node}"),
        name=f"{fpage['name']} ({title})" if fpage["name"] != fpage["header"] else title,
        model=title, manufacturer="Technische Alternative")


class PageEntity(CoordinatorEntity[BlnetCoordinator]):
    """One item of a catalog page."""
    _attr_has_entity_name = True

    def __init__(self, coordinator: BlnetCoordinator, rt: "BlnetRuntime", node: int, pid: str, item: dict) -> None:
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        node_info = rt.catalog["nodes"][str(node)]
        page = node_info["pages"][pid]
        self.rt, self.node, self.pid, self.key, self.group = rt, node, pid, item["key"], page["group"]
        self._attr_unique_id = f"{entry_id}_{node}_{pid}_{item['key']}"
        # "Raumtemperatur Traum.NORMAL"; pages other than the function itself get their title as prefix
        section = item["section"] or ""
        section = section.capitalize() if section.isupper() else section
        parts = [None if self.group == "function" else page["header"].strip().title(),
                 section, item["label"]]
        self._attr_name = " ".join(p for p in parts if p)
        self._attr_device_info = page_device(entry_id, node, node_info, pid)

    @property
    def _item(self) -> dict | None:
        page = self.coordinator.data.get(self.node, {}).get("pages", {}).get(self.pid)
        return next((i for i in page["items"] if i["key"] == self.key), None) if page else None

    @property
    def available(self) -> bool:
        return super().available and self._item is not None

    @property
    def extra_state_attributes(self) -> dict | None:
        item = self._item
        return None if item is None else {"page": self.pid, "param": item["param"], "raw": item["text"]}


@callback
def async_setup_pages(entry: BlnetConfigEntry, async_add_entities, factory) -> None:
    """Add an entity per page item (factory returns None for items the platform ignores), now and
    whenever a coordinator brings new items (slow pages arrive in the background)."""
    rt = entry.runtime_data
    known: set[str] = set()

    @callback
    def _add() -> None:
        new = []
        for coordinator in (rt.fast, rt.slow):
            for node, nd in coordinator.data.items():
                for pid, page in nd.get("pages", {}).items():
                    for item in page["items"]:
                        uid = f"{node}_{pid}_{item['key']}"
                        if uid not in known:
                            known.add(uid)
                            if entity := factory(coordinator, rt, node, pid, item):
                                new.append(entity)
        async_add_entities(new)

    _add()
    for coordinator in (rt.fast, rt.slow):
        entry.async_on_unload(coordinator.async_add_listener(_add))


async def async_setup_entry(hass: HomeAssistant, entry: BlnetConfigEntry) -> bool:
    store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
    catalog = await store.async_load()
    if catalog:
        catalog.setdefault("options", {})
    rt = BlnetRuntime(hass, entry, catalog, store)
    await rt.fast.async_config_entry_first_refresh()
    entry.runtime_data = rt
    registry = dr.async_get(hass)
    for node, nd in rt.fast.data.items():  # nodes first: function devices point at them via via_device
        registry.async_get_or_create(config_entry_id=entry.entry_id,
                                     **node_device_info(entry.entry_id, node, nd["type"]))
    options = dict(entry.options)

    async def _reload_on_options(hass: HomeAssistant, entry: ConfigEntry) -> None:
        if dict(entry.options) != options:  # data changes (reauth/reconfigure) reload on their own
            hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(entry.add_update_listener(_reload_on_options))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_create_background_task(hass, rt.async_option_worker(), "ta_blnet select options")
    entry.async_create_background_task(hass, rt.slow.async_refresh(), "ta_blnet slow pages")
    if catalog is None:  # first start: entities for inputs/outputs now, the full catalog follows
        entry.async_create_background_task(hass, rt.async_first_scan(), "ta_blnet discovery")
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BlnetConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
