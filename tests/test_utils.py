from __future__ import annotations

import json
from datetime import date
from unittest.mock import AsyncMock, patch

import aiohttp
import pytest
from homeassistant.const import ATTR_DATE, CONF_COUNT, CONF_STATE

from custom_components.goveelife.const import CONF_API_COUNT, DOMAIN
from custom_components.goveelife.utils import (
    async_GoveeAPI_CheckApiKey,
    async_GoveeAPI_CountRequests,
    async_GoveeAPI_GetDeviceState,
    async_GoveeAPI_GETRequest,
)
from tests.conftest import build_hass_data

DEVICE_CFG = {"sku": "H6117", "device": "AA:BB", "deviceName": "Strip", "capabilities": []}
POST = "custom_components.goveelife.utils.async_GoveeAPI_POSTRequest"


@pytest.fixture
def ready_hass(hass, mock_config_entry, mock_coordinator):
    hass.data = build_hass_data(mock_config_entry, mock_coordinator, DEVICE_CFG)
    return hass


@pytest.mark.parametrize(
    ("post_result", "return_status_code", "expected"),
    [
        (None, False, False),  # API unreachable - issue #148 (NoneType is not subscriptable)
        (None, True, False),
        (429, True, 429),  # rate limited - must reach the coordinator (issue #13)
        (401, True, 401),
        (500, False, False),
        ({"code": 200}, True, False),  # response without payload
    ],
)
async def test_get_device_state_failures(ready_hass, mock_config_entry, post_result, return_status_code, expected):
    with patch(POST, AsyncMock(return_value=post_result)):
        result = await async_GoveeAPI_GetDeviceState(
            ready_hass, mock_config_entry.entry_id, DEVICE_CFG, return_status_code
        )

    assert result == expected
    assert CONF_STATE not in ready_hass.data[DOMAIN][mock_config_entry.entry_id]


async def test_get_device_state_success(ready_hass, mock_config_entry):
    payload = {"sku": "H6117", "device": "AA:BB", "capabilities": []}
    with patch(POST, AsyncMock(return_value={"code": 200, "payload": payload})):
        result = await async_GoveeAPI_GetDeviceState(ready_hass, mock_config_entry.entry_id, DEVICE_CFG, True)

    assert result is True
    assert ready_hass.data[DOMAIN][mock_config_entry.entry_id][CONF_STATE]["AA:BB"] == payload


async def test_count_requests_restarts_every_day(ready_hass, mock_config_entry):
    counts = []
    with patch("custom_components.goveelife.utils.date") as mock_date:
        for day in (1, 1, 2, 2, 2, 3):
            mock_date.today.return_value = date(2026, 1, day)
            await async_GoveeAPI_CountRequests(ready_hass, mock_config_entry.entry_id)
            count = ready_hass.data[DOMAIN][mock_config_entry.entry_id][CONF_API_COUNT]
            counts.append((count[ATTR_DATE].day, count[CONF_COUNT]))

    assert counts == [(1, 1), (1, 2), (2, 1), (2, 2), (2, 3), (3, 1)]


class _FakeResponse:
    def __init__(self, status, body=None):
        self.status = status
        self._body = body if body is not None else {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return False

    async def text(self):
        return json.dumps(self._body)

    async def json(self):
        return self._body


class _FakeSession:
    def __init__(self, response=None, error=None):
        self._response = response
        self._error = error

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return False

    def get(self, *args, **kwargs):
        if self._error is not None:
            raise self._error
        return self._response


@pytest.mark.parametrize(
    ("session", "return_status_code", "expected"),
    [
        (_FakeSession(_FakeResponse(200, {"data": [{"device": "AA:BB"}]})), True, [{"device": "AA:BB"}]),
        (_FakeSession(_FakeResponse(401)), True, 401),
        (_FakeSession(_FakeResponse(429)), True, 429),
        (_FakeSession(_FakeResponse(500)), True, 500),
        (_FakeSession(error=TimeoutError()), True, None),
        # without return_status_code a failure is always None
        (_FakeSession(_FakeResponse(401)), False, None),
        (_FakeSession(_FakeResponse(429)), False, None),
    ],
)
async def test_get_request_reports_the_failure(ready_hass, mock_config_entry, session, return_status_code, expected):
    with patch("custom_components.goveelife.utils.aiohttp.ClientSession", return_value=session):
        result = await async_GoveeAPI_GETRequest(
            ready_hass, mock_config_entry.entry_id, "user/devices", return_status_code=return_status_code
        )

    assert result == expected


@pytest.mark.parametrize(
    ("status", "exc", "expected"),
    [
        (200, None, None),
        (401, None, "invalid_auth"),
        (429, None, "cannot_connect"),
        (500, None, "cannot_connect"),
        (None, TimeoutError, "cannot_connect"),
        (None, aiohttp.ClientConnectionError, "cannot_connect"),
    ],
)
async def test_check_api_key(hass, aioclient_mock, status, exc, expected):
    url = "https://openapi.api.govee.com/router/api/v1/user/devices"
    if exc is not None:
        aioclient_mock.get(url, exc=exc)
    else:
        aioclient_mock.get(url, status=status, json={"data": []})

    assert await async_GoveeAPI_CheckApiKey(hass, "some-key", 10) == expected
    assert aioclient_mock.mock_calls[0][3]["Govee-API-Key"] == "some-key"
