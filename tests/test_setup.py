from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_API_KEY, CONF_FRIENDLY_NAME, CONF_SCAN_INTERVAL, CONF_TIMEOUT
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.goveelife.const import DOMAIN

GET_REQUEST = "custom_components.goveelife.async_GoveeAPI_GETRequest"


@pytest.fixture
def entry(hass):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="GoveeLife",
        data={CONF_FRIENDLY_NAME: "GoveeLife", CONF_API_KEY: "fake-api-key", CONF_SCAN_INTERVAL: 60, CONF_TIMEOUT: 10},
    )
    entry.add_to_hass(hass)
    return entry


@pytest.mark.parametrize(
    "api_result",
    [
        None,  # Govee API unreachable / timeout
        429,  # rate limited
        500,
        [],  # no usable device list
    ],
)
async def test_setup_retries_on_a_temporary_failure(hass, entry, api_result):
    """Home Assistant must retry the setup instead of leaving the integration down until a reload."""
    with patch(GET_REQUEST, AsyncMock(return_value=api_result)):
        await hass.config_entries.async_setup(entry.entry_id)

    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert entry.entry_id not in hass.data.get(DOMAIN, {})


async def test_setup_starts_reauthentication_when_the_api_key_is_rejected(hass, entry):
    with patch(GET_REQUEST, AsyncMock(return_value=401)):
        await hass.config_entries.async_setup(entry.entry_id)

    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [flow["context"]["source"] for flow in flows] == ["reauth"]
    assert flows[0]["context"]["entry_id"] == entry.entry_id
