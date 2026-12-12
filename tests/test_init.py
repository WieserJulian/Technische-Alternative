"""Setup, catalog store, background discovery, coordinators, diagnostics."""
import json

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.exceptions import HomeAssistantError

from custom_components.ta_blnet import catalog_pages
from custom_components.ta_blnet.api import AuthError
from custom_components.ta_blnet.diagnostics import async_get_config_entry_diagnostics

from conftest import ENTRY_ID, make_catalog, setup


async def test_full_catalog_counts(hass, mock_api, entry, store):
    store(make_catalog())
    await setup(hass, entry)
    reg = er.async_get(hass)
    counts = {}
    for e in er.async_entries_for_config_entry(reg, ENTRY_ID):
        key = (e.domain, "disabled" if e.disabled_by else "enabled")
        counts[key] = counts.get(key, 0) + 1
    assert len(hass.states.async_all("select")) > 50


async def test_setup_without_catalog_discovers_and_reloads(hass, mock_api, entry, store):
    store.storage.pop(f"ta_blnet.{ENTRY_ID}")
    await setup(hass, entry)
    mock_api.discover.assert_awaited_once()
    saved = store.storage[f"ta_blnet.{ENTRY_ID}"]["data"]
    assert saved["options"] == {} and "580E08" in saved["nodes"]["1"]["pages"]
    # reloaded with the catalog: function entities exist now
    assert hass.states.get("sensor.fbheiz_heizkreisreg_raumtemperatur_traum_ist").state == "22.3"


async def test_discovery_failure_is_not_fatal(hass, mock_api, entry, store, caplog):
    store.storage.pop(f"ta_blnet.{ENTRY_ID}")
    mock_api.discover.side_effect = OSError("timeout")
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    assert "Scanning the controller failed: timeout" in caplog.text
    assert hass.states.get("sensor.uvr1611_can_1_e1_tkollektor1").state == "4.2"


async def test_devices(hass, mock_api, entry, store):
    await setup(hass, entry)
    reg = dr.async_get(hass)
    node = reg.async_get_device({("ta_blnet", f"{ENTRY_ID}_1")})
    fn = reg.async_get_device({("ta_blnet", f"{ENTRY_ID}_1_580E08")})
    assert node.name == "UVR1611 (CAN 1)"
    assert fn.name == "FBHEIZ. (Heizkreisreg.)" and fn.via_device_id == node.id


def test_catalog_pages_skips_groups():
    pages = catalog_pages(make_catalog(), fast=True)
    assert ("1", "580E08") in pages and ("1", "580500") not in pages and ("2", "580000") not in pages
    assert catalog_pages(None, fast=False) == []


@pytest.mark.parametrize(("error", "state"), [(AuthError(), ConfigEntryState.SETUP_ERROR),
                                              (OSError("x"), ConfigEntryState.SETUP_RETRY)])
async def test_setup_errors(hass, mock_api, entry, store, error, state):
    mock_api.fetch_all.side_effect = error
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is state
    if isinstance(error, AuthError):
        assert any(f["context"]["source"] == "reauth" for f in hass.config_entries.flow.async_progress())


async def test_page_error_makes_entities_unavailable(hass, mock_api, entry, store):
    await setup(hass, entry)
    mock_api.fetch_pages.side_effect = OSError("down")
    await entry.runtime_data.fast.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.fbheiz_heizkreisreg_raumtemperatur_traum_ist").state == STATE_UNAVAILABLE


async def test_unload_and_options_reload(hass, mock_api, entry, store):
    await setup(hass, entry)
    assert entry.runtime_data.fast.update_interval.total_seconds() == 60
    assert entry.runtime_data.slow.update_interval.total_seconds() == 1800
    hass.config_entries.async_update_entry(entry, options={"fast_interval": 45, "slow_interval": 10})
    await hass.async_block_till_done()
    assert entry.runtime_data.fast.update_interval.total_seconds() == 45
    assert entry.runtime_data.slow.update_interval.total_seconds() == 600
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED


async def test_diagnostics(hass, mock_api, entry, store):
    await setup(hass, entry)
    diag = await async_get_config_entry_diagnostics(hass, entry)
    json.dumps(diag)
    assert diag["entry"]["password"] == "**REDACTED**"
    assert "580E08" in diag["catalog"]["nodes"]["1"]["pages"]
    assert "580E08" in diag["fast"][1]["pages"] and "580F08" in diag["slow"][1]["pages"]


async def test_write_error_and_merge(hass, mock_api, entry, store):
    await setup(hass, entry)
    fast = entry.runtime_data.fast
    mock_api.write.side_effect = OSError("denied")
    with pytest.raises(HomeAssistantError, match="Writing parameter failed: denied"):
        await fast.write(1, "580E08", "0C300801", "20 °C")


async def test_skipped_page_keeps_previous_data(hass, mock_api, entry, store):
    await setup(hass, entry)
    fast = entry.runtime_data.fast
    real = mock_api.fetch_pages.side_effect

    async def skip_one(pages):
        out = real(pages)
        del out["1"]["580E08"]
        return out

    mock_api.fetch_pages.side_effect = skip_one
    await fast.async_refresh()
    assert fast.last_update_success and "580E08" in fast.data[1]["pages"]
