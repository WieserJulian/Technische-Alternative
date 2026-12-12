"""Entities: sensors, binary sensors, selects, buttons."""
import pytest
from homeassistant.const import EVENT_HOMEASSISTANT_FINAL_WRITE, STATE_UNAVAILABLE, EntityCategory
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from conftest import ENTRY_ID, PAGES, entity, setup

FN = "fbheiz_heizkreisreg"


async def test_existing_entities_keep_unique_ids(hass, mock_api, entry, store):
    await setup(hass, entry)
    reg = er.async_get(hass)
    for uid, domain in [("in_1", "sensor"), ("out_15_value", "sensor"), ("out_1", "binary_sensor"),
                        ("out_1_mode", "select")]:
        assert reg.async_get_entity_id(domain, "ta_blnet", f"{ENTRY_ID}_1_{uid}")
    assert hass.states.get("sensor.can_mon_can_2_e1_raumtemp").state == "22.3"
    s = hass.states.get("sensor.uvr1611_can_1_e1_tkollektor1")
    assert (s.state, s.attributes["device_class"], s.attributes["unit_of_measurement"]) == ("4.2", "temperature", "°C")
    assert hass.states.get("sensor.uvr1611_can_1_e15_durchfl_sol").attributes["unit_of_measurement"] == "l/h"
    assert hass.states.get("sensor.uvr1611_can_1_a10_misch_hzkr").state == "AUS"
    # a mode the page does not show (e.g. mixer shows "ZU") leaves the select without a current option
    mode = entity(hass, "select.uvr1611_can_1_a1_pumpe_solar1_mode")
    mode.coordinator.data[1]["outputs"][1].update(mode="X", state="Y")
    assert mode.current_option is None
    assert hass.states.get("binary_sensor.uvr1611_can_1_a1_pumpe_solar1").state == "off"


async def test_page_sensors_and_defaults(hass, mock_api, entry, store):
    await setup(hass, entry)
    reg = er.async_get(hass)
    s = hass.states.get(f"sensor.{FN}_raumtemperatur_traum_ist")
    assert s.state == "22.3" and s.attributes["state_class"] == "measurement"
    assert s.attributes["page"] == "580E08" and s.attributes["raw"] == "22,3 °C" and s.attributes["param"] is None
    assert s.attributes["friendly_name"] == "FBHEIZ. (Heizkreisreg.) Raumtemperatur Traum.IST"
    assert hass.states.get(f"sensor.{FN}_funktionsstatus_mischer_restlaufz").attributes["device_class"] == "duration"
    assert hass.states.get(f"binary_sensor.{FN}_funktionsstatus_freigabe_pumpe").state == "on"
    assert hass.states.get(f"binary_sensor.{FN}_funktionsstatus_mischer_status").state == "off"
    # text sensors of function/version groups are enabled diagnostics, other groups are opt-in
    e = reg.async_get("sensor.uvr1611_can_1_regelung_winter_betriebssyst")
    assert e.entity_category is EntityCategory.DIAGNOSTIC and not e.disabled_by
    assert reg.async_get("sensor.uvr1611_can_1_netzwerk_status").disabled_by
    assert reg.async_get(f"sensor.{FN}_funktionsstatus_schaltbedingungen_traum").disabled_by
    # slow-page values (590408) are disabled diagnostics
    for uid, domain in [("590408_vorlaufsolltemp_tvorl_soll", "sensor"), ("590408_mischer_status", "binary_sensor"),
                        ("59B105_waermemenge", "sensor")]:
        e = reg.async_get(reg.async_get_entity_id(domain, "ta_blnet", f"{ENTRY_ID}_1_{uid}"))
        assert e.disabled_by and e.entity_category is EntityCategory.DIAGNOSTIC
    # parameters: config selects, enabled for function/time program/clock, opt-in elsewhere
    assert reg.async_get(f"select.{FN}_zeitprog_beginn_1").entity_category is EntityCategory.CONFIG
    assert not reg.async_get(f"select.{FN}_raumtemperatur_traum_normal").disabled_by
    assert reg.async_get("select.uvr1611_can_1_eingang_1_typ").disabled_by
    assert reg.async_get("select.uvr1611_can_1_netzwerk_freigabe").disabled_by


async def test_enabled_slow_entities(hass, mock_api, entry, store):
    """Opt-in slow-page entities work once enabled (registry change reloads the entry)."""
    await setup(hass, entry)
    reg = er.async_get(hass)
    ids = {reg.async_get_entity_id(d, "ta_blnet", f"{ENTRY_ID}_1_{u}"): None for d, u in [
        ("sensor", "590408_vorlaufsolltemp_tvorl_soll"), ("sensor", "59B105_waermemenge"),
        ("sensor", "59B105_status"), ("binary_sensor", "590408_mischer_status")]}
    for eid in ids:
        reg.async_update_entity(eid, disabled_by=None)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    s = hass.states.get("sensor.wmz_solar_waermemengenz_waermemenge")
    assert (s.state, s.attributes["device_class"], s.attributes["state_class"]) == (
        "939.7", "energy", "total_increasing")
    assert hass.states.get("sensor.wmz_solar_waermemengenz_status").state == "UNKALIBRIERT"
    for uid, domain, value in [("590408_vorlaufsolltemp_tvorl_soll", "sensor", "5.0"),
                               ("590408_mischer_status", "binary_sensor", "off")]:
        assert hass.states.get(reg.async_get_entity_id(domain, "ta_blnet", f"{ENTRY_ID}_1_{uid}")).state == value


async def test_select_options_lazy_and_cached(hass, mock_api, entry, store):
    await setup(hass, entry)
    eid = f"select.{FN}_raumtemperatur_traum_normal"
    state = hass.states.get(eid)
    assert state.state == "22 °C" and "20 °C" in state.attributes["options"]
    # fetched once for every enabled select, never for the disabled ones, then saved in the store
    params = {p for c in mock_api.get_options_many.await_args_list for _, p in c.args[0]}
    assert mock_api.get_options_many.await_count <= 3  # batched, not one login per select
    assert "0C300801" in params and "80200101" not in params
    assert entry.runtime_data.catalog["options"]["1:0C300801"][0].startswith("blw")
    # a second start finds them in the stored catalog and does not ask the controller again
    hass.bus.async_fire(EVENT_HOMEASSISTANT_FINAL_WRITE)  # flushes the delayed store write
    await hass.async_block_till_done()
    assert "1:0C300801" in store.storage[f"ta_blnet.{ENTRY_ID}"]["data"]["options"]
    mock_api.get_options_many.reset_mock()
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    mock_api.get_options_many.assert_not_awaited()
    assert "20 °C" in hass.states.get(eid).attributes["options"]


async def test_select_option_before_options_are_known(hass, mock_api, entry, store):
    mock_api.get_options_many.side_effect = OSError("busy")
    await setup(hass, entry)
    state = hass.states.get(f"select.{FN}_raumtemperatur_traum_normal")
    assert state.state == "22 °C" and state.attributes["options"] == ["22 °C"]


async def test_select_option_failure_is_logged(hass, mock_api, entry, store, caplog):
    mock_api.get_options_many.side_effect = OSError("busy")
    await setup(hass, entry)
    assert "Cannot read select options: busy" in caplog.text


async def test_write_parameter(hass, mock_api, entry, store):
    await setup(hass, entry)
    eid = f"select.{FN}_zeitprog_beginn_1"
    page = {**PAGES["580F08"], "items": [dict(i) for i in PAGES["580F08"]["items"]]}
    page["items"][0]["text"] = "07,00"
    mock_api.write.side_effect = None
    mock_api.write.return_value = page
    await hass.services.async_call("select", "select_option", {"entity_id": eid, "option": "07,00"}, blocking=True)
    mock_api.write.assert_awaited_once_with(1, "580F08", "31200801", "07,00")
    assert hass.states.get(eid).state == "07,00"
    mock_api.write.side_effect = OSError("denied")
    with pytest.raises(HomeAssistantError, match="denied"):
        await hass.services.async_call("select", "select_option", {"entity_id": eid, "option": "08,00"},
                                       blocking=True)


async def test_output_mode(hass, mock_api, entry, store):
    await setup(hass, entry)
    eid = "select.uvr1611_can_1_a1_pumpe_solar1_mode"
    assert hass.states.get(eid).state == "AUTO"
    await hass.services.async_call("select", "select_option", {"entity_id": eid, "option": "EIN"}, blocking=True)
    mock_api.set_output.assert_awaited_once_with(1, "A12001", "EIN")
    mock_api.set_output.side_effect = OSError("denied")
    with pytest.raises(HomeAssistantError, match="Setting output failed: denied"):
        await hass.services.async_call("select", "select_option", {"entity_id": eid, "option": "AUS"}, blocking=True)


async def test_vanished_items_make_entities_unavailable(hass, mock_api, entry, store):
    mock_api.get_options_many.side_effect = OSError("busy")
    await setup(hass, entry)
    fast = entry.runtime_data.fast
    ids = [f"sensor.{FN}_raumtemperatur_traum_ist", f"binary_sensor.{FN}_funktionsstatus_freigabe_pumpe",
           f"select.{FN}_betrieb", "sensor.uvr1611_can_1_e1_tkollektor1", "binary_sensor.uvr1611_can_1_a1_pumpe_solar1",
           "select.uvr1611_can_1_a1_pumpe_solar1_mode", "sensor.uvr1611_can_1_a10_misch_hzkr"]
    objects = [entity(hass, i) for i in ids]
    fast.data[1]["pages"] = {}
    fast.data[1]["inputs"] = {}
    fast.data[1]["outputs"] = {}
    fast.async_set_updated_data(fast.data)
    await hass.async_block_till_done()
    for eid in ids[:3]:  # page entities; input/output entities have always shown "unknown" for this
        assert hass.states.get(eid).state == STATE_UNAVAILABLE
    # the properties themselves stay safe
    props = ["native_value", "is_on", "current_option", "native_value", "is_on", "current_option", "native_value"]
    assert [getattr(o, p) for o, p in zip(objects, props, strict=True)] == [None] * 7
    assert objects[2].options == [] and objects[0].extra_state_attributes is None


async def test_buttons(hass, mock_api, entry, store):
    await setup(hass, entry)
    mock_api.discover.reset_mock()
    await hass.services.async_call("button", "press", {"entity_id": "button.uvr1611_can_1_rescan_controller"},
                                   blocking=True)
    await hass.async_block_till_done()
    mock_api.discover.assert_awaited_once()
    # options learned earlier survive a rescan
    assert "1:0C300801" in store.storage[f"ta_blnet.{ENTRY_ID}"]["data"]["options"]
    mock_api.fetch_pages.reset_mock()
    await hass.services.async_call("button", "press", {"entity_id": "button.uvr1611_can_1_refresh_parameters"},
                                   blocking=True)
    assert {pid for _, pid in mock_api.fetch_pages.await_args.args[0]} >= {"580F08", "590408"}
    mock_api.discover.side_effect = OSError("timeout")
    with pytest.raises(HomeAssistantError, match="Scanning the controller failed"):
        await hass.services.async_call("button", "press", {"entity_id": "button.uvr1611_can_1_rescan_controller"},
                                       blocking=True)


async def test_new_items_appear_without_reload(hass, mock_api, entry, store):
    """Slow pages arrive after setup; their entities are added when the coordinator updates."""
    await setup(hass, entry)
    slow = entry.runtime_data.slow
    assert hass.states.get(f"select.{FN}_zeitprog_extra") is None
    slow.data[1]["pages"]["580F08"]["items"].append(dict(PAGES["580F08"]["items"][0], key="extra", label="Extra"))
    slow.async_set_updated_data(slow.data)
    await hass.async_block_till_done()
    assert hass.states.get(f"select.{FN}_zeitprog_extra").state == "06,00"


async def test_clock_values_match_options(hass, mock_api, entry, store):
    await setup(hass, entry)
    for label in ("tag", "monat"):  # page shows "12." -> option "12"
        assert hass.states.get(f"select.uvr1611_can_1_datum_uhrzeit_{label}").state == "12"
    assert hass.states.get("select.uvr1611_can_1_datum_uhrzeit_stunde").state == "10"
    assert hass.states.get("select.uvr1611_can_1_datum_uhrzeit_jahr").state == "026"  # page "2026"
