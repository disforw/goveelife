from __future__ import annotations

from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.const import CONF_STATE
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import UpdateFailed
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.goveelife.const import DOMAIN
from custom_components.goveelife.entities import GoveeAPIUpdateCoordinator
from custom_components.goveelife.sensor import GoveeLifeSensor
from tests.conftest import build_hass_data

TEMPERATURE_CAP = {"type": "devices.capabilities.property", "instance": "sensorTemperature"}
DEVICE_CFG = {
    "sku": "H5179",
    "device": "AA:BB:CC:DD:EE:FF:00:11",
    "deviceName": "Wifi Thermometer",
    "type": "devices.types.thermometer",
    "capabilities": [TEMPERATURE_CAP],
}
CACHED_ONLINE_STATE = {
    "capabilities": [
        {"type": "devices.capabilities.online", "instance": "online", "state": {"value": True}},
        {**TEMPERATURE_CAP, "state": {"value": 68.2}},
    ]
}
GET_STATE = "custom_components.goveelife.entities.async_GoveeAPI_GetDeviceState"
SCAN_INTERVAL = timedelta(seconds=60)  # build_hass_data's CONF_SCAN_INTERVAL


@pytest.fixture
def coordinator(hass, mock_config_entry, mock_coordinator):
    hass.data.update(build_hass_data(mock_config_entry, mock_coordinator, DEVICE_CFG))
    coordinator = GoveeAPIUpdateCoordinator(hass, mock_config_entry.entry_id, DEVICE_CFG)
    # A coordinator only schedules the next poll while something listens to it
    unsub = coordinator.async_add_listener(lambda: None)
    yield coordinator
    unsub()


async def _wait_one_poll_interval(hass):
    async_fire_time_changed(hass, dt_util.utcnow() + SCAN_INTERVAL + timedelta(seconds=1))
    await hass.async_block_till_done()


async def test_successful_poll(hass, coordinator):
    with patch(GET_STATE, AsyncMock(return_value=True)):
        await coordinator.async_refresh()

    assert coordinator.last_update_success
    assert coordinator.last_exception is None


@pytest.mark.parametrize(
    "failure",
    [
        429,  # rate limited: transient, must not be treated as an authentication failure
        500,
        False,  # API unreachable or response without payload
        TimeoutError(),
    ],
    ids=["rate_limited", "server_error", "unreachable", "timeout"],
)
async def test_failed_poll_is_retried_on_next_interval(hass, coordinator, failure):
    get_state = AsyncMock(side_effect=[failure, True])
    with patch(GET_STATE, get_state):
        await coordinator.async_refresh()

        assert not coordinator.last_update_success
        assert type(coordinator.last_exception) is UpdateFailed

        await _wait_one_poll_interval(hass)

    assert get_state.await_count == 2
    assert coordinator.last_update_success


async def test_unauthorized_stops_polling(hass, coordinator):
    get_state = AsyncMock(side_effect=[401, True])
    with patch(GET_STATE, get_state):
        await coordinator.async_refresh()

        assert not coordinator.last_update_success
        assert isinstance(coordinator.last_exception, ConfigEntryAuthFailed)

        await _wait_one_poll_interval(hass)

    assert get_state.await_count == 1


async def test_entity_is_unavailable_while_polls_fail(hass, mock_config_entry, coordinator):
    # The cache still holds the last reading and says the device is online
    hass.data[DOMAIN][mock_config_entry.entry_id][CONF_STATE] = {DEVICE_CFG["device"]: CACHED_ONLINE_STATE}
    sensor = GoveeLifeSensor(hass, mock_config_entry, coordinator, DEVICE_CFG, platform="sensor", cap=TEMPERATURE_CAP)
    assert sensor.available

    with patch(GET_STATE, AsyncMock(side_effect=[429, True])):
        await coordinator.async_refresh()

        assert not sensor.available

        await _wait_one_poll_interval(hass)

    assert sensor.available
