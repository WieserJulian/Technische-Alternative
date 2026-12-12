"""Config, options, reauth and reconfigure flows."""
from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType

from custom_components.ta_blnet.api import AuthError
from custom_components.ta_blnet.const import DOMAIN

from conftest import fetch_all_ok, setup

@pytest.fixture
def no_setup():
    with patch("custom_components.ta_blnet.async_setup_entry", return_value=True) as m:
        yield m


USER = {"host": " 10.0.0.9 ", "password": "pw"}


async def start(hass):
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})


async def test_user_flow(hass, mock_api, no_setup):
    result = await start(hass)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "BL-NET (10.0.0.9)"
    assert result["data"] == {"host": "10.0.0.9", "password": "pw"}


@pytest.mark.parametrize(("error", "key"), [(AuthError(), "invalid_auth"), (OSError("x"), "cannot_connect")])
async def test_user_flow_errors_then_success(hass, mock_api, no_setup, error, key):
    mock_api.fetch_all.side_effect = error
    result = await hass.config_entries.flow.async_configure((await start(hass))["flow_id"], USER)
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": key}
    mock_api.fetch_all.side_effect = fetch_all_ok
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER)
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_already_configured(hass, mock_api, entry):
    result = await hass.config_entries.flow.async_configure((await start(hass))["flow_id"],
                                                            {"host": "10.0.0.2", "password": "pw"})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"


async def test_options_flow(hass, mock_api, entry, store):
    await setup(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM and result["step_id"] == "init"
    result = await hass.config_entries.options.async_configure(result["flow_id"],
                                                               {"fast_interval": 45.0, "slow_interval": 10.0})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {"fast_interval": 45, "slow_interval": 10}
    await hass.async_block_till_done()
    # the form now offers the saved values as defaults
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert {str(k): k.default() for k in result["data_schema"].schema} == {"fast_interval": 45, "slow_interval": 10}


async def test_reauth(hass, mock_api, entry, store):
    mock_api.fetch_all.side_effect = AuthError()
    assert not await hass.config_entries.async_setup(entry.entry_id)
    mock_api.fetch_all.side_effect = fetch_all_ok
    result = next(iter(hass.config_entries.flow.async_progress()))
    assert result["step_id"] == "reauth_confirm"
    form = await hass.config_entries.flow.async_configure(result["flow_id"])
    assert form["description_placeholders"]["host"] == "10.0.0.2"
    mock_api.fetch_all.side_effect = AuthError()
    form = await hass.config_entries.flow.async_configure(result["flow_id"], {"password": "bad"})
    assert form["errors"] == {"base": "invalid_auth"}
    mock_api.fetch_all.side_effect = fetch_all_ok
    done = await hass.config_entries.flow.async_configure(result["flow_id"], {"password": "new"})
    assert done["type"] is FlowResultType.ABORT and done["reason"] == "reauth_successful"
    assert entry.data == {"host": "10.0.0.2", "password": "new"}
    await hass.async_block_till_done()


async def test_reconfigure(hass, mock_api, entry, store):
    await setup(hass, entry)
    result = await entry.start_reconfigure_flow(hass)
    assert result["step_id"] == "reconfigure"
    mock_api.fetch_all.side_effect = OSError("x")
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"host": "10.0.0.5", "password": "p2"})
    assert result["errors"] == {"base": "cannot_connect"}
    mock_api.fetch_all.side_effect = fetch_all_ok
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"host": "10.0.0.5", "password": "p2"})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "reconfigure_successful"
    assert entry.data == {"host": "10.0.0.5", "password": "p2"} and entry.unique_id == "10.0.0.5"
    assert entry.title == "BL-NET (10.0.0.5)"
    await hass.async_block_till_done()
