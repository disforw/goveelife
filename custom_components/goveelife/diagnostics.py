"""Diagnostics support for the Govee Life integration."""

from __future__ import annotations

import logging
from typing import (
    Any,
    Final,
)

from homeassistant.components.diagnostics import REDACTED, async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_API_KEY,
    CONF_DEVICES,
    CONF_STATE,
)
from homeassistant.core import HomeAssistant

from .const import (
    DOMAIN,
)

REDACT_CONFIG = {CONF_API_KEY}
# The device ID is a MAC address based identifier: it is replaced by a placeholder instead of being
# redacted, so the device list and the device states of one device can still be matched in a report
REDACT_CLOUD_DEVICES = {"deviceName"}
REDACT_CLOUD_STATES = {"deviceName"}

_LOGGER: Final = logging.getLogger(__name__)
platform = "diagnostics"


def _device_placeholders(devices: list[dict[str, Any]]) -> dict[str, str]:
    """Map every real device ID to a placeholder (device_1, device_2, ...)."""
    placeholders: dict[str, str] = {}
    for device_cfg in devices:
        device_id = device_cfg.get("device")
        if device_id is not None and device_id not in placeholders:
            placeholders[device_id] = f"device_{len(placeholders) + 1}"
    return placeholders


def _redact_device(data: dict[str, Any], to_redact: set[str], placeholders: dict[str, str]) -> dict[str, Any]:
    """Redact the device name and replace the device ID of one device record."""
    redacted = async_redact_data(data, to_redact)
    if "device" in redacted:
        redacted["device"] = placeholders.get(redacted["device"], REDACTED)
    return redacted


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    _LOGGER.debug("Returning %s platform entry: %s", platform, entry.entry_id)
    diag: dict[str, Any] = {}
    try:
        _LOGGER.debug(
            "%s - async_get_config_entry_diagnostics %s: Add config entry configuration to output",
            entry.entry_id,
            platform,
        )
        diag["config"] = async_redact_data(entry.as_dict(), REDACT_CONFIG)
    except Exception as e:
        _LOGGER.error(
            "%s - async_get_config_entry_diagnostics %s: Adding config entry configuration to output failed: %s (%s.%s)",
            entry.entry_id,
            platform,
            str(e),
            e.__class__.__module__,
            type(e).__name__,
        )
        # return False

    entry_data = hass.data[DOMAIN][entry.entry_id]
    placeholders = _device_placeholders(entry_data.get(CONF_DEVICES, []))
    try:
        _LOGGER.debug(
            "%s - async_get_config_entry_diagnostics %s: Add cloud received device list", entry.entry_id, platform
        )
        diag["cloud_devices"] = [
            _redact_device(device_cfg, REDACT_CLOUD_DEVICES, placeholders) for device_cfg in entry_data[CONF_DEVICES]
        ]
    except Exception as e:
        _LOGGER.error(
            "%s - async_get_config_entry_diagnostics %s: Add cloud received device list failed: %s (%s.%s)",
            entry.entry_id,
            platform,
            str(e),
            e.__class__.__module__,
            type(e).__name__,
        )
        # return False

    try:
        _LOGGER.debug(
            "%s - async_get_config_entry_diagnostics %s: Add cloud received device states", entry.entry_id, platform
        )
        # the device IDs are the keys of the states
        diag["cloud_states"] = {
            placeholders.get(device_id, REDACTED): _redact_device(state, REDACT_CLOUD_STATES, placeholders)
            for device_id, state in entry_data[CONF_STATE].items()
        }
    except Exception as e:
        _LOGGER.error(
            "%s - async_get_config_entry_diagnostics %s: Add cloud received device states: %s (%s.%s)",
            entry.entry_id,
            platform,
            str(e),
            e.__class__.__module__,
            type(e).__name__,
        )
        # return False

    return diag
