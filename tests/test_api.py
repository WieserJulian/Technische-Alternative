"""api.py against saved pages: parser over every fixture, and the client against a fake BL-NET server."""
import asyncio
import json
import re

import aiohttp
import pytest
import pytest_asyncio
from aiohttp.test_utils import TestServer

from api_fake import FakeBlnet, FIX
from custom_components.ta_blnet import api

PAGES = {p.stem: p for p in sorted((FIX / "pages").glob("n*_*.htm"))}


def parse(name: str) -> dict:
    return api.parse_page(PAGES[name].read_bytes().decode("latin-1"))


def item(page: dict, key: str) -> dict:
    return next(i for i in page["items"] if i["key"] == key)


# --- parser -----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("name", PAGES)
def test_every_fixture_page(name):
    html = PAGES[name].read_bytes().decode("latin-1")
    page = api.parse_page(html)
    assert page["available"] == ("verf&uuml;gbar" not in html)
    block = re.search(r'<div class="c" style="width:21em;">(.*?)</div>', html, re.S)[1]
    assert sorted(i["param"] for i in page["items"] if i["param"]) == sorted(re.findall(r'<span id="(\w{8})">', block))
    keys = [i["key"] for i in page["items"]]
    assert len(keys) == len(set(keys))
    for i in page["items"]:
        assert i["kind"] in ("number", "text", "state", "check") and i["key"] and i["label"]
        assert (i["value"] is not None) == (i["kind"] == "number")
    assert json.loads(json.dumps(page)) == page


def test_heat_meter_page():
    page = parse("n1_580E05")
    assert (page["header"], page["title"], page["links"]) == (
        "WAERMEMENGENZ.", "UVR1611 / Knoten 1", ["59B005", "59B105"])
    assert item(page, "waermemenge") == {
        "key": "waermemenge", "section": None, "label": "WAERMEMENGE", "text": "0 939,7 kWh",
        "value": 939.7, "unit": "kWh", "param": None, "kind": "number"}
    assert item(page, "81350501")["value"] == 1.0 and item(page, "81350501")["unit"] == "%"
    assert item(page, "bez")["text"] == "WMZ SOLAR" and item(page, "status")["text"] == "UNKALIBRIERT"
    assert item(page, "durchfl")["unit"] == "l/h" and item(page, "diff")["unit"] == "K"


def test_counter_page():
    page = parse("n1_580E06")
    assert item(page, "betriebsdauer") == {
        "key": "betriebsdauer", "section": None, "label": "Betriebsdauer", "text": "20 Std 57 Min",
        "value": 20.95, "unit": "h", "param": None, "kind": "number"}
    assert item(page, "02380601")["kind"] == "text" and item(page, "02380601")["text"] == "BETRIEBSSTDZ."


def test_heating_circuit_page():
    page = parse("n1_580E08")
    assert page["links"] == ["590508", "590308", "590408", "580F08", "590008", "590108", "590208", "590608"]
    assert item(page, "0C300801") == {
        "key": "0C300801", "section": "RAUMTEMPERATUR", "label": "Traum.NORMAL", "text": "22 °C",
        "value": 22.0, "unit": "°C", "param": "0C300801", "kind": "number"}
    assert item(page, "1D300801")["text"] == "ZEIT/AUTO"
    assert item(page, "betrieb_status") | {"x": 0} == {
        "key": "betrieb_status", "section": None, "label": "BETRIEB Status", "text": "ABGESENKT", "value": None,
        "unit": None, "param": None, "kind": "text", "x": 0}
    assert not [i for i in page["items"] if i["label"].endswith("Status") and i["text"] in ("Einschalt-", "unbenutzt")]
    assert not [i for i in page["items"] if i["label"] == "Tauss.IST"]  # "-----" rows are skipped


def test_time_program_pages():
    page = parse("n1_580F08")
    assert [(i["label"], i["text"], i["param"]) for i in page["items"][:4]] == [
        ("Beginn 1", "06,00", "31200801"), ("Ende 1", "08,00", "41200801"),
        ("Beginn 2", "00,00", "32200801"), ("Ende 2", "00,00", "42200801")]
    assert page["items"][0]["kind"] == "text" and len(page["items"]) == 6
    assert [i["param"] for i in parse("n1_580E09")["items"] if i["param"]] == ["31200901", "41200901"]
    assert item(parse("n1_582B00"), "01230101")["text"] == "00,00"


def test_status_and_overview_pages():
    page = parse("n1_590508")
    assert item(page, "freigabe_fbheiz") | {"x": 0} == {
        "key": "freigabe_fbheiz", "section": None, "label": "FREIGABE FBHEIZ.", "text": "on", "value": None,
        "unit": None, "param": None, "kind": "check", "x": 0}
    assert item(page, "mischer_status")["kind"] == "state" and item(page, "mischer_restlaufz")["unit"] == "Sek"
    overview = parse("n1_580400")
    assert item(overview, "eingang_4")["value"] == 42.1 and item(overview, "eingang_15")["unit"] == "l/h"
    assert "eingang_12" not in [i["key"] for i in overview["items"]]
    clock = parse("n1_580300")
    assert [i["param"] for i in clock["items"]][1:] == ["14200101", "15200101", "16200101", "13200101", "12200101",
                                                    "11200101"]
    assert item(clock, "16200101")["value"] == 2026.0


def test_status_pages_missing_check_marker_means_off():
    page = parse("n1_593207")
    assert item(page, "pumpe_tref_max") | {"x": 0} == {
        "key": "pumpe_tref_max", "section": "PUMPE", "label": "Tref.MAX", "text": "off", "value": None,
        "unit": None, "param": None, "kind": "check", "x": 0}
    assert item(page, "pumpe_tzub_min")["text"] == "on"
    assert item(parse("n1_590508"), "mischer_frostschutzbetrieb")["text"] == "off"
    solar = parse("n1_595201")  # "DIFFERENZ" is followed by rows: a heading, not a check
    assert "differenz" not in [i["key"] for i in solar["items"]] and item(solar, "differenz_vorrang")["text"] == "on"


def test_version_clock_and_calibration_pages():
    version = parse("n1_580100")
    assert [(i["label"], i["text"], i["kind"]) for i in version["items"]] == [
        ("Bezeichnung", "Example Street 1", "text"), ("Version", "20260301", "text"),
        ("Programm", "Winter", "text"), ("Betriebssyst", "A4.02DE", "text")]
    clock = parse("n1_580300")
    assert [(i["label"], i["text"], i["param"]) for i in clock["items"]] == [
        ("Wochentag", "Samstag", None), ("Tag", "12.", "14200101"), ("Monat", "12.", "15200101"),
        ("Jahr", "2026", "16200101"), ("Zeitmodus", "Normalzeit", "13200101"), ("Stunde", "10", "12200101"),
        ("Minute", "14", "11200101")]
    diff = item(parse("n1_59B105"), "differenz")
    assert (diff["value"], diff["unit"], diff["kind"], diff["text"]) == (0.0, "K", "number", "0,00 K")


def test_unavailable_and_blockless_pages():
    assert parse("n1_580200")["available"] is False
    assert api.parse_page("<html></html>") == {"header": "", "title": "", "available": False, "items": [],
                                                "links": []}
    assert parse("n1_581E01")["items"] == []


def test_duplicate_keys_get_suffix():
    html = '<div class="c" style="width:21em;">A: 1 K<br>A: 2 K<br>A: 3 K<br></div>'
    assert [i["key"] for i in api.parse_page(html)["items"]] == ["a", "a_2", "a_3"]


def test_parse_options_labels():
    assert api.parse_options(PAGES_PAR("0D300801"))[1]["22 °C"] == "22"
    assert api.parse_options("<html></html>") is None


def PAGES_PAR(param):
    return json.loads((FIX / "par_options.json").read_text())[param]


def test_groups():
    groups = {"580500": "inputs", "580600": "outputs", "580400": "overview", "580300": "clock",
              "580100": "version", "581E01": "version", "580000": "menu", "580701": "menu", "580800": "menu",
              "580900": "network", "582600": "network", "583C00": "network", "582C00": "network",
              "580C01": "input_param", "580D10": "output_param", "582D01": "output_status",
              "580E08": "function", "580F08": "time_program", "582301": "message", "582508": "message",
              "582E00": "datalog", "582B00": "antiblock", "590508": "function_detail", "5A0106": "function_detail",
              "593207": "function_detail", "595201": "function_detail",
              "580200": "other"}
    assert {pid: api.page_group(pid) for pid in groups} == groups
    fast = {"580500", "580600", "580400", "580300", "580E08", "590508", "593207", "595201", "582508"}
    assert {pid for pid in groups if api.is_fast(pid)} == fast
    assert not api.is_fast("590008") and not api.is_fast("580F08")


# --- client against the fake device ------------------------------------------------------------------------
@pytest_asyncio.fixture
async def dev(socket_enabled):  # real loopback socket for the fake device
    fake = FakeBlnet()
    server = TestServer(fake.app, access_log=None)
    await server.start_server()
    # ThreadedResolver: the default aiodns resolver leaves a pycares thread behind that HA's test plugin rejects
    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(resolver=aiohttp.ThreadedResolver())) as session:
        fake.api = api.BlnetApi(f"{server.host}:{server.port}", fake.password, session)
        yield fake
    await server.close()


@pytest.mark.asyncio
async def test_fetch_all(dev):
    data = await dev.api.fetch_all()
    assert data[1]["type"] == "UVR1611" and data[1]["inputs"][1]["name"] == "TKollektor1"
    assert data[1]["outputs"][1]["ctrl"] == "A12001" and data[2]["type"] == "CAN_MON"
    assert data[2]["inputs"][1]["name"] == "Raumtemp" and data[2]["outputs"] == {}
    assert dev.api.options[(1, "A12001")][0] == "blw91A12001"
    assert (dev.logins, dev.logouts) == (1, 1) and dev.api._cookie is None


@pytest.mark.asyncio
async def test_wrong_password(dev):
    dev.password = "other"
    with pytest.raises(api.AuthError):
        await dev.api.fetch_all()


@pytest.mark.asyncio
async def test_fetch_pages_one_session_one_selection_per_node(dev):
    pages = [("1", "580E08"), ("2", "580000"), ("1", "580F08"), ("1", "580B00")]
    out = await dev.api.fetch_pages(pages)
    assert sorted(out) == ["1", "2"] and sorted(out["1"]) == ["580E08", "580F08"]
    assert out["1"]["580E08"]["header"] == "HEIZKREISREG." and out["2"]["580000"]["items"][0]["value"] == 22.2
    assert dev.requests.count("/can.htm?blaB=1") == 1 and "/580B00.htm" not in dev.requests
    assert (dev.logins, dev.logouts) == (1, 1)


@pytest.mark.asyncio
async def test_discover(dev):
    cat = await dev.api.discover()
    assert json.loads(json.dumps(cat)) == cat and sorted(cat["nodes"]) == ["1", "2"]
    node1 = cat["nodes"]["1"]
    assert node1["type"] == "UVR1611"
    assert node1["pages"]["580E08"] == {"header": "HEIZKREISREG.", "name": "FBHEIZ.", "group": "function",
                                        "fast": True}
    assert node1["pages"]["580E06"]["name"] == "BTR.H.SOL" and node1["pages"]["580100"]["name"] == "Regelung Winter"
    assert node1["pages"]["590008"] == {"header": "HEIZKURVE", "name": "HEIZKURVE", "group": "function_detail",
                                        "fast": False}
    # all 8 message slots are "unbenutzt" in the fixtures -> their state pages are not polled fast
    assert [node1["pages"][f"58250{i}"]["fast"] for i in range(1, 9)] == [False] * 8
    reachable = {pid for pid in node1["pages"]}
    expected = {n[3:] for n, p in PAGES.items() if n.startswith("n1_") and api.parse_page(
        p.read_bytes().decode("latin-1"))["available"]}
    assert reachable == expected - {n for n in expected if n[0:6] in api.BLOCKED}
    assert cat["nodes"]["2"] == {"type": "CAN_MON", "pages": {"580000": {
        "header": "CAN MONITOR KNOTEN 2", "name": "CAN MONITOR KNOTEN 2", "group": "monitor", "fast": True}}}
    asked = {r.split("?")[0][1:7] for r in dev.requests if r.endswith(".htm") or ".htm?" in r}
    assert not asked & api.BLOCKED and not [r for r in dev.requests if "blx" in r]
    assert dev.requests.count("/580500.htm") == 2  # once per node probe; node 1 reuses it for the crawl
    assert (dev.logins, dev.logouts) == (1, 1)


@pytest.mark.asyncio
async def test_stalled_page_is_retried_once_then_skipped(dev):
    dev.fail = {"580F08": 1, "580E08": 2}
    out = await dev.api.fetch_pages([("1", "580E08"), ("1", "580F08"), ("1", "580300")])
    assert sorted(out["1"]) == ["580300", "580F08"]  # retry rescued 580F08, 580E08 is left out
    assert dev.requests.count("/580E08.htm") == 2 and (dev.logins, dev.logouts) == (1, 1)


@pytest.mark.asyncio
async def test_discover_skips_stalled_page(dev):
    dev.fail = {"580E08": 99}  # linked from several pages: stays down
    cat = await dev.api.discover()
    assert "580E08" not in cat["nodes"]["1"]["pages"] and "580E07" in cat["nodes"]["1"]["pages"]


@pytest.mark.asyncio
async def test_get_options_many_one_session(dev):
    await dev.api.get_options(1, "0D300801")
    logins = dev.logins
    got = await dev.api.get_options_many([("1", "0D300801"), (1, "0C300801"), (1, "FFFFFFFF")])
    assert set(got) == {(1, "0D300801"), (1, "0C300801")} and dev.logins == logins + 1
    assert dev.requests.count("/par.htm?blp=0D300801") == 1
    assert await dev.api.get_options_many([(1, "0C300801")]) == {(1, "0C300801"): got[(1, "0C300801")]}
    assert dev.logins == logins + 1  # all cached: no login


@pytest.mark.asyncio
async def test_get_options_cached(dev):
    field, opts = await dev.api.get_options("1", "0D300801")
    assert field == "blwB00D3008" and opts["22 °C"] == "22"
    assert await dev.api.get_options(1, "0D300801") == (field, opts)
    assert dev.requests.count("/par.htm?blp=0D300801") == 1 and dev.api.options[(1, "0D300801")] == (field, opts)
    with pytest.raises(ValueError, match="no options"):
        await dev.api.get_options(1, "FFFFFFFF")
    assert dev.logins == dev.logouts == 2


@pytest.mark.asyncio
async def test_write(dev):
    page = await dev.api.write("1", "580E08", "0D300801", "23 °C")
    assert dev.writes == [(1, "580E08", "blwB00D3008=23")]
    assert page["header"] == "HEIZKREISREG." and item(page, "0D300801")["param"] == "0D300801"
    assert dev.requests[-5:] == ["/can.htm?blaB=1", "/par.htm?blp=0D300801", "/580E08.htm?blwB00D3008=23",
                                 "/580E08.htm", "/main.html?blL=1"]
    assert dev.api.options[(1, "0D300801")][1]["23 °C"] == "23"


@pytest.mark.asyncio
async def test_write_unknown_label_logs_out(dev):
    with pytest.raises(ValueError, match="not an option"):
        await dev.api.write(1, "580E08", "0D300801", "99 °C")
    assert dev.writes == [] and dev.logouts == 1


@pytest.mark.asyncio
async def test_set_output(dev):
    await dev.api.set_output(1, "A12001", "EIN")
    assert dev.writes == [(1, "580600", "blw91A12001=2")]


@pytest.mark.asyncio
async def test_session_expired_retries_once(dev):
    dev.expire = 1
    out = await dev.api.fetch_pages([("1", "580E08")])
    assert out["1"]["580E08"]["available"] and dev.logins == 2 and dev.logouts == 2


@pytest.mark.asyncio
async def test_session_expired_twice_raises(dev):
    dev.expire = 2
    with pytest.raises(api.SessionExpired):
        await dev.api.fetch_pages([("1", "580E08")])
    assert dev.logins == 2 and dev.logouts == 2 and not dev.api._lock.locked()


@pytest.mark.asyncio
async def test_logout_failure_is_ignored(dev):
    dev.fail_logout = True
    await dev.api.fetch_pages([("1", "580E08")])
    assert dev.logouts == 1 and dev.api._cookie is None


@pytest.mark.asyncio
async def test_timeout_still_logs_out(dev):
    dev.delay = 0.3
    dev.api._timeout = aiohttp.ClientTimeout(total=0.1)
    with pytest.raises(asyncio.TimeoutError):
        await dev.api.fetch_pages([("1", "580E08")])
    assert dev.logouts == 1 and not dev.api._lock.locked()


def test_legacy_parsers_edge_cases():
    block = '<div class="c" style="width:21em;">{}</div>'
    assert api.parse_inputs("<html></html>") == {}
    assert api.parse_monitor(block.format("Status: ok<br>Raumtemp.: 21,5 &deg;C")) == {
        1: {"name": "Raumtemp", "value": 21.5, "unit": "°C"}}
    out = api.parse_outputs(block.format("10: Mischer<br>AUTO/AUS<br>auf: AUS<br>11: zu: EIN"))
    assert out[10]["kind"] == "mixer" and out[10]["state"] == "ZU" and 11 not in out
