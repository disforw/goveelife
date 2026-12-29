"""Config flow for Govee Life."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any, Final

from homeassistant import config_entries
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.const import (
    CONF_API_KEY,
    CONF_FRIENDLY_NAME,
    CONF_RESOURCE,
    CONF_TIMEOUT,
)
from homeassistant.core import callback

from .configuration_schema import (
    GOVEELIFE_SCHEMA,
    REAUTH_SCHEMA,
    async_get_OPTIONS_GOVEELIFE_SCHEMA,
)
from .const import (
    DEFAULT_NAME,
    DEFAULT_TIMEOUT,
    DOMAIN,
)
from .utils import async_GoveeAPI_CheckApiKey

_LOGGER: Final = logging.getLogger(__name__)


class ConfigFlowHandler(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Govee Life."""

    VERSION = 1
    data: dict[str, Any] | None = None

    def __init__(self):
        """Initialize the config flow handler."""
        _LOGGER.debug("%s - ConfigFlowHandler: __init__", DOMAIN)

    async def async_step_user(self, user_input: dict[str, Any] | None = None):
        """Handle a flow initialized by the user."""
        _LOGGER.debug("%s - ConfigFlowHandler: async_step_user", DOMAIN)
        try:
            # Removed redundant initialization
            return await self.async_step_resource()
        except Exception as e:
            _LOGGER.error(
                "%s - ConfigFlowHandler: async_step_user failed: %s (%s.%s)",
                DOMAIN,
                str(e),
                e.__class__.__module__,
                type(e).__name__,
            )
            return self.async_abort(reason="exception")

    async def async_step_resource(self, user_input: dict[str, Any] | None = None):
        """Handle resource step in config flow."""
        _LOGGER.debug("%s - ConfigFlowHandler: async_step_resource", DOMAIN)
        try:
            errors: dict[str, str] = {}
            if user_input is not None:
                _LOGGER.debug("%s - ConfigFlowHandler: async_step_resource add user_input to data", DOMAIN)
                self.data = user_input
                return await self.async_step_final()
            return self.async_show_form(step_id=CONF_RESOURCE, data_schema=GOVEELIFE_SCHEMA, errors=errors)
            # via the "step_id" the function calls itself after GUI completion
        except Exception as e:
            _LOGGER.error(
                "%s - ConfigFlowHandler: async_step_resource failed: %s (%s.%s)",
                DOMAIN,
                str(e),
                e.__class__.__module__,
                type(e).__name__,
            )
            return self.async_abort(reason="exception")

    async def async_step_final(self, user_input: dict[str, Any] | None = None):
        """Handle final step in config flow."""
        _LOGGER.debug("%s - ConfigFlowHandler: async_step_final", DOMAIN)
        title = self.data.get(CONF_FRIENDLY_NAME, DEFAULT_NAME)
        return self.async_create_entry(title=title, data=self.data)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Start re-authentication after the Govee API rejected the API key."""
        _LOGGER.debug("%s - ConfigFlowHandler: async_step_reauth", DOMAIN)
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for a new API key and store it once the Govee API accepts it."""
        _LOGGER.debug("%s - ConfigFlowHandler: async_step_reauth_confirm", DOMAIN)
        reauth_entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            error = await async_GoveeAPI_CheckApiKey(
                self.hass,
                user_input[CONF_API_KEY],
                reauth_entry.data.get(CONF_TIMEOUT, DEFAULT_TIMEOUT),
            )
            if error is None:
                return self.async_update_reload_and_abort(
                    reauth_entry, data_updates={CONF_API_KEY: user_input[CONF_API_KEY]}
                )
            errors["base"] = error
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=REAUTH_SCHEMA,
            description_placeholders={"name": reauth_entry.title},
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        """Get the options flow handler."""
        _LOGGER.debug("%s: ConfigFlowHandler - async_get_options_flow", DOMAIN)
        return OptionsFlowHandler(config_entry)


class OptionsFlowHandler(config_entries.OptionsFlow):
    """Handle options flow for Govee Life."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        """Initialize the options flow handler."""
        _LOGGER.debug("%s - OptionsFlowHandler: __init__", DOMAIN)

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> dict[str, Any]:
        """Manage the options for Govee Life."""
        _LOGGER.debug("%s - OptionsFlowHandler: async_step_init", DOMAIN)
        try:
            if not hasattr(self, "data"):
                self.data = {}
            if self.config_entry.source == config_entries.SOURCE_USER:
                return await self.async_step_config_resource()
            else:
                _LOGGER.warning(
                    "%s - OptionsFlowHandler: async_step_init: source not supported: %s",
                    DOMAIN,
                    self.config_entry.source,
                )
                return self.async_abort(reason="not_supported")
        except Exception as e:
            _LOGGER.error(
                "%s - OptionsFlowHandler: async_step_init failed: %s (%s.%s)",
                DOMAIN,
                str(e),
                e.__class__.__module__,
                type(e).__name__,
            )
            return self.async_abort(reason="exception")

    async def async_step_config_resource(self, user_input: dict[str, Any] | None = None):
        """Handle resource configuration step in options flow."""
        _LOGGER.debug("%s - OptionsFlowHandler: async_step_config_resource", DOMAIN)
        try:
            OPTIONS_GOVEELIFE_SCHEMA = await async_get_OPTIONS_GOVEELIFE_SCHEMA(self.config_entry.data)
            if not user_input:
                return self.async_show_form(step_id="config_resource", data_schema=OPTIONS_GOVEELIFE_SCHEMA)
            self.hass.config_entries.async_update_entry(
                self.config_entry, data=user_input, options=self.config_entry.options
            )
            _LOGGER.debug("%s - OptionsFlowHandler: async_step_config_resource complete", DOMAIN)
            return await self.async_step_final()
        except Exception as e:
            _LOGGER.error(
                "%s - OptionsFlowHandler: async_step_config_resource failed: %s (%s.%s)",
                DOMAIN,
                str(e),
                e.__class__.__module__,
                type(e).__name__,
            )
            return self.async_abort(reason="exception")

    async def async_step_final(self):
        """Handle final step in options flow."""
        try:
            _LOGGER.debug("%s - OptionsFlowHandler: async_step_final", DOMAIN)
            return self.async_create_entry(title="", data={})
            # title=self.data.get(CONF_FRIENDLY_NAME, DEFAULT_NAME)
            # return self.async_create_entry(title=title, data=self.data)
        except Exception as e:
            _LOGGER.error(
                "%s - OptionsFlowHandler: async_step_final failed: %s (%s.%s)",
                DOMAIN,
                str(e),
                e.__class__.__module__,
                type(e).__name__,
            )
            return self.async_abort(reason="exception")
