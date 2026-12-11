"""Base entities for the Govee Life integration."""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import timedelta
from typing import Final

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_FRIENDLY_NAME,
    CONF_PARAMS,
    CONF_SCAN_INTERVAL,
    CONF_STATE,
    CONF_TIMEOUT,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.entity import (
    DeviceInfo,
    Entity,
    generate_entity_id,
)
from homeassistant.helpers.update_coordinator import CoordinatorEntity, DataUpdateCoordinator, UpdateFailed

from .const import (
    DEFAULT_NAME,
    DOMAIN,
    STATE_DEBUG_FILENAME,
)
from .utils import async_GoveeAPI_GetDeviceState

_LOGGER: Final = logging.getLogger(__name__)


class GoveeLifePlatformEntity(CoordinatorEntity, Entity):
    """Base class for Govee Life integration."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, coordinator, device_cfg, **kwargs) -> None:
        """Initialize the entity."""
        try:
            platform = kwargs.get("platform", "entities")
            self._api_id = str(entry.data.get(CONF_FRIENDLY_NAME, DEFAULT_NAME))
            self._identifier = (str(device_cfg.get("device")).replace(":", "") + "_" + platform).lower()

            _LOGGER.debug("%s - %s: __init__", self._api_id, self._identifier)
            self._device_cfg = device_cfg
            self._entry = entry
            self._entry_id = self._entry.entry_id
            self.hass = hass

            self._name = self._device_cfg.get("deviceName")

            # self._icon = None
            # self._device_class = None
            # self._unit_of_measurement = None
            # self._entity_category = None

            self._entity_id = self._name.lower()
            self.uniqueid = self._identifier + "_" + self._entity_id

            self._attributes = {}
            # self._attributes['description'] = self._entity_cfg.get('description', None)
            self._state = STATE_UNKNOWN

            super().__init__(coordinator)

            # _LOGGER.debug("%s - %s: __init__ kwargs = %s", self._api_id, self._identifier, kwargs)
            self._init_platform_specific(**kwargs)
            self.entity_id = generate_entity_id(platform + ".{}", self._entity_id, hass=hass)
            _LOGGER.debug("%s - %s: __init__ complete (uid: %s)", self._api_id, self._identifier, self.uniqueid)
            # ProgrammingDebug(self,True)
        except Exception as e:
            _LOGGER.error(
                "%s - %s: __init__ failed: %s (%s.%s)",
                self._api_id,
                self._identifier,
                str(e),
                e.__class__.__module__,
                type(e).__name__,
            )
            raise RuntimeError(f"{self._api_id} - {getattr(self, '_identifier', '?')}: __init__ failed: {e}") from e

    def _init_platform_specific(self, **kwargs):
        """Platform specific init actions"""
        # do nothing here as this is only a drop-in option for other platforms
        # do not put actions in a try / except block - execeptions should be covered by __init__
        pass

    @property
    def name(self) -> str | None:
        """Return the name of the entity."""
        return self._name

    #    @property
    #    def description(self) -> str | None:
    #        """Return the description of the entity."""
    #        return self._description

    #    @property
    #    def icon(self) -> str | None:
    #        """Return the icon of the entity"""
    #        return self._icon

    #    @property
    #    def device_class(self) -> str | None:
    #        """Return the device_class of the entity."""
    #        return self._device_class

    #    @property
    #    def unit_of_measurement(self) -> str | None:
    #        """Return the unit_of_measurement of the entity."""
    #        return self._unit_of_measurement

    #    @property
    #    def entity_category(self) -> EntityCategory | None:
    #        """Return the entity_category of the entity."""
    #        return None

    @property
    def state(self) -> str | None:
        """Return the current state of the entity."""
        return self._state

    @property
    def extra_state_attributes(self):
        """Return the state attributes of the entity."""
        return self._attributes

    @property
    def unique_id(self) -> str | None:
        """Return the unique identifier for this entity."""
        return self.uniqueid

    @property
    def available(self) -> bool:
        """Return if device is available."""
        # _LOGGER.debug("%s - %s: available", self._api_id, self._identifier)
        if not self.coordinator.last_update_success:
            # A failed poll leaves the previous state in the cache: don't present it as current
            return False
        try:
            entry_data = self.hass.data[DOMAIN][self._entry_id]
            d = self._device_cfg.get("device")
            capabilities = entry_data[CONF_STATE][d].get("capabilities", [])
            value = False
            for cap in capabilities:
                if cap["type"] == "devices.capabilities.online":
                    cap_state = cap.get("state", None)
                    if cap_state is not None:
                        value = cap_state.get("value", False)
            # _LOGGER.debug("%s - %s: available result: %s", self._api_id, self._identifier, value)
            return value
        except KeyError:
            # State not yet populated (e.g. API unreachable on startup) — not an error
            return False
        except Exception as e:
            _LOGGER.error(
                "%s - available: Failed: %s (%s.%s)", self._entry_id, str(e), e.__class__.__module__, type(e).__name__
            )
            return False

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information for device registry."""
        # _LOGGER.debug("%s - %s: device_info", self._api_id, self._identifier)
        info = DeviceInfo(
            identifiers={(DOMAIN, self._device_cfg.get("device", None))},
            manufacturer=DOMAIN,
            model=self._device_cfg.get("sku", STATE_UNKNOWN),
            name=self._device_cfg.get("deviceName", STATE_UNKNOWN),
            hw_version=str(self._device_cfg.get("type", STATE_UNKNOWN)).split(".")[-1],
        )
        # _LOGGER.debug("%s - %s: device_info result: %s", self._api_id, self._identifier, info)
        return info

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        # _LOGGER.debug("%s - %s: _handle_coordinator_update", self._api_id, self._identifier)
        self.async_write_ha_state()


class GoveeAPIUpdateCoordinator(DataUpdateCoordinator):
    """State update coordinator for GoveeAPI."""

    def __init__(self, hass, entry_id, device_cfg):
        """Initialize the coordinator."""
        self._identifier = (str(device_cfg["device"]).replace(":", "")) + "_GoveeAPIUpdate"
        _LOGGER.debug("%s - async_GoveeAPI_GetDeviceState: __init__", self._identifier)
        scan_interval = hass.data[DOMAIN][entry_id][CONF_PARAMS][CONF_SCAN_INTERVAL]
        super().__init__(hass, _LOGGER, name=self._identifier, update_interval=timedelta(seconds=scan_interval))
        self._entry_id = entry_id
        self._device_cfg = device_cfg

    async def _async_update_data(self):
        """Fetch data from the API endpoint.

        A failed poll raises UpdateFailed, so the coordinator records the failure and polls again
        on the next interval. Only a 401 (API key rejected) is an authentication failure:
        ConfigEntryAuthFailed stops polling until the entry is reloaded, so a rate limit (429)
        must not raise it.
        """
        self._update_scan_interval()
        try:
            entry_data = self.hass.data[DOMAIN][self._entry_id]
            async with asyncio.timeout(entry_data[CONF_PARAMS][CONF_TIMEOUT]):
                result = await async_GoveeAPI_GetDeviceState(self.hass, self._entry_id, self._device_cfg, True)
        except TimeoutError as e:
            raise UpdateFailed("Govee API unreachable (timeout), will retry on next poll") from e
        except Exception as e:
            raise UpdateFailed(
                f"Govee API state request failed: {e} ({e.__class__.__module__}.{type(e).__name__})"
            ) from e

        if result == 401:
            raise ConfigEntryAuthFailed("Govee API rejected the API key (HTTP 401)")
        if result is not True:
            # 429 (rate limit), other HTTP errors, or no usable response: retry on the next poll
            raise UpdateFailed(f"Govee API state request failed ({result}), will retry on next poll")

    def _update_scan_interval(self) -> None:
        """Apply a changed scan interval from the entry options (or the debug interval)."""
        try:
            entry_data = self.hass.data[DOMAIN][self._entry_id]
            scan_interval = entry_data.get(CONF_SCAN_INTERVAL)
            debug_file = os.path.dirname(os.path.realpath(__file__)) + STATE_DEBUG_FILENAME
            if os.path.isfile(debug_file) and scan_interval is None:
                scan_interval = 3600
                _LOGGER.info("%s - GoveeAPIUpdateCoordinator: debug poll interval is %s seconds", DOMAIN, scan_interval)

            if scan_interval is not None:
                scan_interval = timedelta(seconds=scan_interval)
                if scan_interval != self.update_interval:
                    self.update_interval = scan_interval
        except Exception as e:
            _LOGGER.warning(
                "%s - GoveeAPIUpdateCoordinator: update interval change failed: %s (%s.%s)",
                self._entry_id,
                str(e),
                e.__class__.__module__,
                type(e).__name__,
            )
