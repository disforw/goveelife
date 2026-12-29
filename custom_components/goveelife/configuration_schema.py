"""Configuration schema for Govee Life."""

from __future__ import annotations

import logging
from typing import Final

import homeassistant.helpers.config_validation as cv
import voluptuous as vol
from homeassistant.const import (
    CONF_API_KEY,
    CONF_FRIENDLY_NAME,
    CONF_SCAN_INTERVAL,
    CONF_TIMEOUT,
)
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import (
    DEFAULT_NAME,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_TIMEOUT,
    DOMAIN,
)

_LOGGER: Final = logging.getLogger(__name__)

# The API key is a credential: render it as a password field so it is not shown in clear text
API_KEY_SELECTOR: Final = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))

# Re-authentication only asks for the new API key
REAUTH_SCHEMA: Final = vol.Schema({vol.Required(CONF_API_KEY): API_KEY_SELECTOR})

GOVEELIFE_SCHEMA: Final = vol.Schema(
    {
        vol.Required(CONF_FRIENDLY_NAME, default=DEFAULT_NAME): cv.string,
        vol.Required(CONF_API_KEY): API_KEY_SELECTOR,
        vol.Optional(CONF_SCAN_INTERVAL, default=DEFAULT_POLL_INTERVAL): cv.positive_int,
        vol.Optional(CONF_TIMEOUT, default=DEFAULT_TIMEOUT): cv.positive_int,
    }
)


async def async_get_OPTIONS_GOVEELIFE_SCHEMA(current_data):
    """Async: return an schema object with current values as default"""
    try:
        _LOGGER.debug("%s - async_get_OPTIONS_GOVEELIFE_SCHEMA", DOMAIN)
        # _LOGGER.debug("%s - async_get_OPTIONS_GOVEELIFE_SCHEMA: current_data: %s", DOMAIN, current_data)

        # Add description for scan_interval
        scan_interval_desc = vol.Optional(
            CONF_SCAN_INTERVAL,
            default=current_data.get(CONF_SCAN_INTERVAL, DEFAULT_POLL_INTERVAL),
            description="Poll interval in seconds. API limit: 10,000 requests/day. Recommended: 300s (5min) for 20+ devices",
        )

        OPTIONS_GOVEELIFE_SCHEMA: Final = vol.Schema(
            {
                vol.Required(CONF_FRIENDLY_NAME, default=current_data.get(CONF_FRIENDLY_NAME, DEFAULT_NAME)): cv.string,
                vol.Required(CONF_API_KEY, default=current_data.get(CONF_API_KEY)): API_KEY_SELECTOR,
                scan_interval_desc: cv.positive_int,
                vol.Optional(CONF_TIMEOUT, default=current_data.get(CONF_TIMEOUT, DEFAULT_TIMEOUT)): cv.positive_int,
            }
        )
        return OPTIONS_GOVEELIFE_SCHEMA
    except Exception as e:
        _LOGGER.error(
            "%s - async_get_OPTIONS_GOVEELIFE_SCHEMA: failed: %s (%s.%s)",
            DOMAIN,
            str(e),
            e.__class__.__module__,
            type(e).__name__,
        )
        return GOVEELIFE_SCHEMA
