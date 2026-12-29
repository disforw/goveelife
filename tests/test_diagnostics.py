from __future__ import annotations

import json
from unittest.mock import MagicMock

from homeassistant.const import CONF_API_KEY, CONF_DEVICES, CONF_FRIENDLY_NAME, CONF_STATE

from custom_components.goveelife.const import DOMAIN
from custom_components.goveelife.diagnostics import async_get_config_entry_diagnostics

API_KEY = "super-secret-api-key"
DEVICES = [
    {
        "sku": "H6008",
        "device": "AA:BB:CC:DD:EE:FF:00:11",
        "deviceName": "Bedroom Bulb",
        "type": "devices.types.light",
        "capabilities": [{"type": "devices.capabilities.on_off", "instance": "powerSwitch"}],
    },
    {
        "sku": "H7130",
        "device": "11:22:33:44:55:66:77:88",
        "deviceName": "Office Heater",
        "type": "devices.types.heater",
        "capabilities": [],
    },
]
STATES = {
    device["device"]: {
        "sku": device["sku"],
        "device": device["device"],
        "capabilities": [{"type": "devices.capabilities.online", "instance": "online", "state": {"value": True}}],
    }
    for device in DEVICES
}


async def test_diagnostics_redact_api_key_and_device_identifiers():
    hass = MagicMock()
    entry = MagicMock()
    entry.entry_id = "test_entry_id"
    entry.as_dict.return_value = {"data": {CONF_FRIENDLY_NAME: "GoveeLife", CONF_API_KEY: API_KEY}}
    hass.data = {DOMAIN: {entry.entry_id: {CONF_DEVICES: DEVICES, CONF_STATE: STATES}}}

    diag = await async_get_config_entry_diagnostics(hass, entry)

    dump = json.dumps(diag)
    for secret in (API_KEY, "Bedroom Bulb", "Office Heater", "AA:BB:CC:DD:EE:FF:00:11", "11:22:33:44:55:66:77:88"):
        assert secret not in dump

    # the capability dump itself stays useful for bug reports
    assert [d["sku"] for d in diag["cloud_devices"]] == ["H6008", "H7130"]
    assert diag["cloud_devices"][0]["capabilities"] == DEVICES[0]["capabilities"]
    # the placeholders match between the device list and the device states, in the keys and the values
    assert [d["device"] for d in diag["cloud_devices"]] == ["device_1", "device_2"]
    assert list(diag["cloud_states"]) == ["device_1", "device_2"]
    assert diag["cloud_states"]["device_2"]["device"] == "device_2"
    assert diag["cloud_states"]["device_2"]["sku"] == "H7130"
    # the input must not be modified
    assert DEVICES[0]["device"] == "AA:BB:CC:DD:EE:FF:00:11"
    assert STATES["AA:BB:CC:DD:EE:FF:00:11"]["device"] == "AA:BB:CC:DD:EE:FF:00:11"
