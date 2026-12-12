"""Shared fixtures: a fake BlnetApi fed with the saved pages, parsed by the real parser."""
import copy
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

import custom_components.ta_blnet  # noqa: F401 - imported early so the integration is found
from custom_components.ta_blnet import api
from custom_components.ta_blnet.const import DOMAIN

FIX = Path(__file__).parent / "fixtures"
ENTRY_ID = "abc123"
PAR_OPTIONS = json.loads((FIX / "par_options.json").read_text())


def read(name: str) -> str:
    return (FIX / name).read_bytes().decode("latin-1")


PAGES = {p.stem[3:]: api.parse_page(read(f"pages/{p.name}")) for p in sorted((FIX / "pages").glob("n1_*.htm"))}
MONITOR = api.parse_page(read("pages/n2_580000.htm"))
FETCH_ALL = {
    1: {"type": "UVR1611", "inputs": api.parse_inputs(read("n1_580500.htm")),
        "outputs": api.parse_outputs(read("n1_580600.htm"))},
    2: {"type": "CAN_MON", "inputs": api.parse_monitor(read("n2_580000.htm")), "outputs": {}},
}


def fetch_all_ok():
    return copy.deepcopy(FETCH_ALL)


def make_catalog(pids=None) -> dict:
    """What api.discover() would return, for all fixture pages or only `pids` (+ always the skipped groups)."""
    pages = {}
    for pid, page in PAGES.items():
        if page["available"] and (pids is None or pid in pids):
            name = next((i["text"] for i in page["items"] if i["label"] == "BEZ."), page["header"])
            pages[pid] = {"header": page["header"], "name": name, "group": api.page_group(pid),
                          "fast": api.is_fast(pid)}
    return {"nodes": {"1": {"type": "UVR1611", "pages": pages},
                      "2": {"type": "CAN_MON", "pages": {"580000": {
                          "header": MONITOR["header"], "name": MONITOR["header"], "group": "monitor", "fast": True}}}}}


# a small but representative catalog: function + status + time program, clock, version, input params, network
SMALL = {"580E08", "590508", "590308", "580F08", "580300", "580100", "580C01", "580900", "580500", "582501",
         "590408", "59B105", "580E05"}


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture
def mock_api():
    def fetch_pages(pages):
        out: dict = {}
        for node, pid in pages:
            out.setdefault(node, {})[pid] = copy.deepcopy(PAGES[pid])
        return out

    def get_options_many(items):
        return {(int(n), p): api.parse_options(PAR_OPTIONS[p]) for n, p in items}

    with patch("custom_components.ta_blnet.BlnetApi") as cls, \
            patch("custom_components.ta_blnet.config_flow.BlnetApi", cls), \
            patch("custom_components.ta_blnet.async_get_clientsession"), \
            patch("custom_components.ta_blnet.config_flow.async_get_clientsession"):
        a = cls.return_value
        a.options = {(1, o["ctrl"]): api.parse_options(PAR_OPTIONS[o["ctrl"] + "01"])
                     for o in FETCH_ALL[1]["outputs"].values() if o["ctrl"]}
        a.fetch_all = AsyncMock(side_effect=fetch_all_ok)
        a.fetch_pages = AsyncMock(side_effect=fetch_pages)
        a.discover = AsyncMock(side_effect=lambda: make_catalog())
        a.get_options_many = AsyncMock(side_effect=get_options_many)
        a.write = AsyncMock(side_effect=lambda node, pid, param, label: copy.deepcopy(PAGES[pid]))
        a.set_output = AsyncMock()
        yield a


@pytest.fixture
def entry(hass):
    e = MockConfigEntry(domain=DOMAIN, entry_id=ENTRY_ID, unique_id="10.0.0.2",
                        data={"host": "10.0.0.2", "password": "secret"})
    e.add_to_hass(hass)
    return e


@pytest.fixture
def store(hass_storage):
    """Preload the catalog store (small catalog by default); returns a setter."""
    def put(catalog):
        hass_storage[f"ta_blnet.{ENTRY_ID}"] = {"version": 1, "minor_version": 1, "key": f"ta_blnet.{ENTRY_ID}",
                                                "data": catalog}
    put(make_catalog(SMALL))
    put.storage = hass_storage
    return put


async def setup(hass, entry):
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def entity(hass, entity_id):
    """The entity object behind an entity id (for properties that never show up in states)."""
    return hass.data[entity_id.split(".")[0]].get_entity(entity_id)
