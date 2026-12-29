from __future__ import annotations

import logging
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.const import CONF_API_KEY, CONF_FRIENDLY_NAME, CONF_SCAN_INTERVAL, CONF_TIMEOUT
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.selector import TextSelector
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goveelife.configuration_schema import (
    GOVEELIFE_SCHEMA,
    REAUTH_SCHEMA,
    async_get_OPTIONS_GOVEELIFE_SCHEMA,
)
from custom_components.goveelife.const import DOMAIN

API_KEY = "secret-api-key-0123456789"
NEW_API_KEY = "new-secret-api-key-9876543210"
CHECK_API_KEY = "custom_components.goveelife.config_flow.async_GoveeAPI_CheckApiKey"
SETUP_ENTRY = "custom_components.goveelife.async_setup_entry"


def _api_key_selector(schema):
    return next(validator for key, validator in schema.schema.items() if key == CONF_API_KEY)


@pytest.mark.parametrize("schema", [GOVEELIFE_SCHEMA, REAUTH_SCHEMA])
def test_api_key_is_a_password_field(schema):
    selector = _api_key_selector(schema)

    assert isinstance(selector, TextSelector)
    assert selector.config["type"] == "password"


async def test_options_schema_api_key_is_a_password_field():
    schema = await async_get_OPTIONS_GOVEELIFE_SCHEMA({CONF_API_KEY: API_KEY})

    assert _api_key_selector(schema).config["type"] == "password"


async def test_user_flow_creates_an_entry_without_logging_the_api_key(hass, caplog):
    caplog.set_level(logging.DEBUG)

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "resource"

    with patch(SETUP_ENTRY, return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_FRIENDLY_NAME: "GoveeLife", CONF_API_KEY: API_KEY, CONF_SCAN_INTERVAL: 60, CONF_TIMEOUT: 10},
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_API_KEY] == API_KEY
    assert API_KEY not in caplog.text


async def test_options_flow_does_not_log_the_api_key(hass, caplog):
    caplog.set_level(logging.DEBUG)
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_FRIENDLY_NAME: "GoveeLife", CONF_API_KEY: API_KEY, CONF_SCAN_INTERVAL: 60, CONF_TIMEOUT: 10},
    )
    entry.add_to_hass(hass)

    with patch(SETUP_ENTRY, return_value=True):
        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {CONF_FRIENDLY_NAME: "GoveeLife", CONF_API_KEY: NEW_API_KEY, CONF_SCAN_INTERVAL: 120, CONF_TIMEOUT: 10},
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.data[CONF_API_KEY] == NEW_API_KEY
    assert API_KEY not in caplog.text
    assert NEW_API_KEY not in caplog.text


@pytest.fixture
def entry(hass):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="GoveeLife",
        data={CONF_FRIENDLY_NAME: "GoveeLife", CONF_API_KEY: API_KEY, CONF_SCAN_INTERVAL: 60, CONF_TIMEOUT: 10},
    )
    entry.add_to_hass(hass)
    return entry


async def test_reauth_updates_the_api_key(hass, entry, caplog):
    caplog.set_level(logging.DEBUG)
    result = await entry.start_reauth_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"

    with patch(CHECK_API_KEY, AsyncMock(return_value=None)) as check, patch(SETUP_ENTRY, return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_API_KEY: NEW_API_KEY})
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_API_KEY] == NEW_API_KEY
    # the other settings are kept
    assert entry.data[CONF_SCAN_INTERVAL] == 60
    assert check.await_args.args[1:] == (NEW_API_KEY, 10)
    assert NEW_API_KEY not in caplog.text


@pytest.mark.parametrize("error", ["invalid_auth", "cannot_connect"])
async def test_reauth_keeps_the_old_api_key_when_the_new_one_fails(hass, entry, error):
    result = await entry.start_reauth_flow(hass)

    with patch(CHECK_API_KEY, AsyncMock(return_value=error)):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_API_KEY: NEW_API_KEY})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"
    assert result["errors"] == {"base": error}
    assert entry.data[CONF_API_KEY] == API_KEY
