"""Climate entities for the Govee Life integration."""

from __future__ import annotations

import logging
from typing import Final

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_DEVICES,
    STATE_UNKNOWN,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import CONF_COORDINATORS, DOMAIN
from .entities import GoveeLifePlatformEntity
from .utils import GoveeAPI_GetCachedStateValue, async_GoveeAPI_ControlDevice

_LOGGER: Final = logging.getLogger(__name__)
PLATFORM = "climate"
PLATFORM_DEVICE_TYPES = [
    "devices.types.heater",
    "devices.types.kettle",
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    """Set up the climate platform."""
    _LOGGER.debug("Setting up %s platform entry: %s | %s", PLATFORM, DOMAIN, entry.entry_id)
    entities = []

    try:
        entry_data = hass.data[DOMAIN][entry.entry_id]
        api_devices = entry_data[CONF_DEVICES]
    except Exception as e:
        _LOGGER.error(
            "%s - async_setup_entry %s: Failed to get cloud devices from data store: %s (%s.%s)",
            entry.entry_id,
            PLATFORM,
            str(e),
            e.__class__.__module__,
            type(e).__name__,
        )
        return

    for device_cfg in api_devices:
        try:
            if device_cfg.get("type") not in PLATFORM_DEVICE_TYPES:
                continue
            device = device_cfg.get("device")
            coordinator = entry_data[CONF_COORDINATORS][device]
            entity = GoveeLifeClimate(hass, entry, coordinator, device_cfg, platform=PLATFORM)
            entities.append(entity)
        except Exception as e:
            _LOGGER.error(
                "%s - async_setup_entry %s: Failed to setup device: %s (%s.%s)",
                entry.entry_id,
                PLATFORM,
                str(e),
                e.__class__.__module__,
                type(e).__name__,
            )
            return

    if entities:
        async_add_entities(entities)


class GoveeLifeClimate(ClimateEntity, GoveeLifePlatformEntity):
    """Climate class for Govee Life integration."""

    _enable_turn_on_off_backwards_compatibility = False

    def __init__(self, hass, entry, coordinator, device_cfg, **kwargs):
        """Initialize the climate entity."""
        self._attr_hvac_modes = []
        self._attr_hvac_modes_mapping = {}
        self._attr_hvac_modes_mapping_set = {}
        self._attr_preset_modes = []
        self._attr_preset_modes_mapping = {}
        self._attr_preset_modes_mapping_set = {}
        self._range_temperature_unit = None
        self._temperature_setting_instance = None
        super().__init__(hass, entry, coordinator, device_cfg, **kwargs)

    def _init_platform_specific(self, **kwargs):
        """Platform specific init actions."""
        _LOGGER.debug("%s - %s: _init_platform_specific", self._api_id, self._identifier)
        capabilities = self._device_cfg.get("capabilities", [])

        _LOGGER.debug(
            "%s - %s: _init_platform_specific: processing devices request capabilities", self._api_id, self._identifier
        )
        for cap in capabilities:
            if cap["type"] == "devices.capabilities.on_off":
                for option in cap["parameters"]["options"]:
                    if option["name"] == "on":
                        self._attr_supported_features |= ClimateEntityFeature.TURN_ON
                        self._attr_hvac_modes.append(HVACMode.HEAT_COOL)
                        self._attr_hvac_modes_mapping[option["value"]] = HVACMode.HEAT_COOL
                        self._attr_hvac_modes_mapping_set[HVACMode.HEAT_COOL] = option["value"]
                    elif option["name"] == "off":
                        self._attr_supported_features |= ClimateEntityFeature.TURN_OFF
                        self._attr_hvac_modes.append(HVACMode.OFF)
                        self._attr_hvac_modes_mapping[option["value"]] = HVACMode.OFF
                        self._attr_hvac_modes_mapping_set[HVACMode.OFF] = option["value"]
                    else:
                        _LOGGER.warning(
                            "%s - %s: _init_platform_specific: unknown on_off option: %s",
                            self._api_id,
                            self._identifier,
                            option,
                        )
            elif cap["type"] == "devices.capabilities.temperature_setting" and (
                cap["instance"] in ["targetTemperature", "sliderTemperature"]
            ):
                self._attr_supported_features |= ClimateEntityFeature.TARGET_TEMPERATURE
                self._temperature_setting_instance = cap["instance"]
                for field in cap["parameters"]["fields"]:
                    if field["fieldName"] == "temperature":
                        self._attr_max_temp = field["range"]["max"]
                        self._attr_min_temp = field["range"]["min"]
                        self._attr_target_temperature_step = field["range"]["precision"]
                    elif field["fieldName"] == "unit":
                        # the min/max range above is expressed in this unit, while the unit actually
                        # reported by the device may differ - remember it so the bounds can be converted
                        self._range_temperature_unit = UnitOfTemperature[field["defaultValue"].upper()]
                    elif field["fieldName"] == "autoStop":
                        pass  # TO-BE-DONE: implement as switch entity type
            elif cap["type"] == "devices.capabilities.work_mode":
                self._attr_supported_features |= ClimateEntityFeature.PRESET_MODE
                for capFieldWork in cap["parameters"]["fields"]:
                    if not capFieldWork["fieldName"] == "workMode":
                        continue
                    # Clear any existing modes to prevent duplicates
                    self._attr_preset_modes = []
                    self._attr_preset_modes_mapping = {}
                    self._attr_preset_modes_mapping_set = {}

                    # modeValue's own options are keyed by workMode name, not by workMode value:
                    # each entry is either a plain default (e.g. Boiling's fixed 0) or a nested
                    # ENUM of that mode's own sub-settings (e.g. Coffee's 1-4 recipe presets).
                    mode_value_field = next(
                        (f for f in cap["parameters"]["fields"] if f["fieldName"] == "modeValue"), None
                    )
                    mode_value_options = {opt["name"]: opt for opt in (mode_value_field or {}).get("options", [])}

                    for workOption in capFieldWork.get("options", []):
                        if workOption["name"] not in self._attr_preset_modes:
                            self._attr_preset_modes.append(workOption["name"])
                            self._attr_preset_modes_mapping[workOption["name"]] = workOption["value"]
                            # Get the modeValue to send for this mode: its own default, or - when it
                            # has none and only a nested ENUM of sub-settings - the first of those,
                            # since 0 is only a valid value when the capability actually declares it
                            mode_value = 0
                            mode_value_option = mode_value_options.get(workOption["name"])
                            if mode_value_option:
                                if "defaultValue" in mode_value_option:
                                    mode_value = mode_value_option["defaultValue"]
                                elif mode_value_option.get("options"):
                                    mode_value = mode_value_option["options"][0].get("value", 0)
                            self._attr_preset_modes_mapping_set[workOption["name"]] = {
                                "workMode": workOption["value"],
                                "modeValue": mode_value,
                            }
            elif cap["type"] == "devices.capabilities.property" and cap["instance"] == "sensorTemperature":
                pass  # do nothing as this is handled within 'native_current_temperature' property
            else:
                _LOGGER.debug(
                    "%s - %s: _init_platform_specific: cap unhandled: %s", self._api_id, self._identifier, cap
                )

    @property
    def hvac_mode(self) -> str:
        """Return the hvac_mode of the entity."""
        value = GoveeAPI_GetCachedStateValue(
            self.hass, self._entry_id, self._device_cfg.get("device"), "devices.capabilities.on_off", "powerSwitch"
        )
        v = self._attr_hvac_modes_mapping.get(value, STATE_UNKNOWN)
        if v == STATE_UNKNOWN:
            _LOGGER.warning("%s - %s: hvac_mode: invalid value: %s", self._api_id, self._identifier, value)
            _LOGGER.debug(
                "%s - %s: hvac_mode: valid are: %s", self._api_id, self._identifier, self._attr_hvac_modes_mapping
            )
        return v

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Set new target hvac mode."""
        state_capability = {
            "type": "devices.capabilities.on_off",
            "instance": "powerSwitch",
            "value": self._attr_hvac_modes_mapping_set[hvac_mode],
        }
        if await async_GoveeAPI_ControlDevice(self.hass, self._entry_id, self._device_cfg, state_capability):
            self.async_write_ha_state()
        return None

    async def async_turn_off(self) -> None:
        """Turn the entity off."""
        await self.async_set_hvac_mode(HVACMode.OFF)

    async def async_turn_on(self) -> None:
        """Turn the entity on."""
        await self.async_set_hvac_mode(HVACMode.HEAT_COOL)

    @property
    def preset_mode(self) -> str | None:
        """Return the preset_mode of the entity."""
        value = GoveeAPI_GetCachedStateValue(
            self.hass, self._entry_id, self._device_cfg.get("device"), "devices.capabilities.work_mode", "workMode"
        )
        if value is None:
            return None
        work_mode = value.get("workMode")
        if work_mode is None:
            return None

        # Find the preset mode name that matches this workMode value
        for preset_name, preset_value in self._attr_preset_modes_mapping.items():
            if preset_value == work_mode:
                return preset_name

        return None

    async def async_set_preset_mode(self, preset_mode) -> None:
        """Set new target preset mode."""
        state_capability = {
            "type": "devices.capabilities.work_mode",
            "instance": "workMode",
            "value": self._attr_preset_modes_mapping_set[preset_mode],
        }
        if await async_GoveeAPI_ControlDevice(self.hass, self._entry_id, self._device_cfg, state_capability):
            self.async_write_ha_state()
        return None

    def _convert_range_temperature(self, value: float) -> float:
        """Convert a bound from the unit its capability range was declared in to the entity unit."""
        range_unit = self._range_temperature_unit
        unit = self.native_temperature_unit
        if range_unit is None or unit is None or range_unit == unit:
            return float(value)
        return round(TemperatureConverter.convert(float(value), range_unit, unit))

    @property
    def min_temp(self) -> float:
        """Return the minimum temperature, converted to the unit reported by the device."""
        if getattr(self, "_attr_min_temp", None) is None:
            return super().min_temp
        return self._convert_range_temperature(self._attr_min_temp)

    @property
    def max_temp(self) -> float:
        """Return the maximum temperature, converted to the unit reported by the device."""
        if getattr(self, "_attr_max_temp", None) is None:
            return super().max_temp
        return self._convert_range_temperature(self._attr_max_temp)

    @property
    def native_temperature_unit(self) -> str:
        """Return the temperature unit of the entity."""
        value = GoveeAPI_GetCachedStateValue(
            self.hass,
            self._entry_id,
            self._device_cfg.get("device"),
            "devices.capabilities.temperature_setting",
            "targetTemperature",
        )
        if value is not None:
            return UnitOfTemperature[value.get("unit", "CELSIUS").upper()]

        value = GoveeAPI_GetCachedStateValue(
            self.hass,
            self._entry_id,
            self._device_cfg.get("device"),
            "devices.capabilities.temperature_setting",
            "sliderTemperature",
        )
        if value is not None:
            return UnitOfTemperature[value.get("unit", "CELSIUS").upper()]

        return UnitOfTemperature.CELSIUS

    @property
    def native_target_temperature(self) -> float | None:
        """Return the target temperature of the entity."""
        # Read the setpoint from the temperature_setting instance the device exposes:
        # heaters such as the H7130 use targetTemperature, kettles such as the H7170 use sliderTemperature.
        # Both report the setpoint under the "targetTemperature" key.
        value = GoveeAPI_GetCachedStateValue(
            self.hass,
            self._entry_id,
            self._device_cfg.get("device"),
            "devices.capabilities.temperature_setting",
            self._temperature_setting_instance or "sliderTemperature",
        )
        _LOGGER.debug("%s - %s: target_temperature: setting value: %s", self._api_id, self._identifier, value)
        if value is not None:
            temperature = value.get("targetTemperature")
            if temperature is not None:
                return float(temperature)

        # Without a reported setpoint, fall back to the work mode's modeValue - but only where it is a
        # temperature. For most modes it is a level or a recipe number (heater gearMode Low/Medium/High
        # = 1/2/3, kettle Tea/Coffee presets 1-4), which is never a valid temperature of the device,
        # while a mode such as the H713B's Auto reports its setpoint (e.g. 22) there.
        work_mode = GoveeAPI_GetCachedStateValue(
            self.hass, self._entry_id, self._device_cfg.get("device"), "devices.capabilities.work_mode", "workMode"
        )
        mode_value = work_mode.get("modeValue") if isinstance(work_mode, dict) else None
        if isinstance(mode_value, (int, float)) and self.min_temp <= mode_value <= self.max_temp:
            return float(mode_value)
        return None

    async def async_set_temperature(self, **kwargs) -> None:
        """Set new target temperature."""
        instance = self._temperature_setting_instance or "targetTemperature"
        value = GoveeAPI_GetCachedStateValue(
            self.hass,
            self._entry_id,
            self._device_cfg.get("device"),
            "devices.capabilities.temperature_setting",
            instance,
        )
        # devices exposing only sliderTemperature have no targetTemperature state to read back,
        # so fall back to the unit the entity itself reports rather than assuming Celsius
        default_unit = "Fahrenheit" if self.native_temperature_unit == UnitOfTemperature.FAHRENHEIT else "Celsius"
        unit = (value or {}).get("unit", default_unit)
        state_capability = {
            "type": "devices.capabilities.temperature_setting",
            "instance": instance,
            "value": {
                "temperature": kwargs["temperature"],
                "unit": unit,
            },
        }
        if await async_GoveeAPI_ControlDevice(self.hass, self._entry_id, self._device_cfg, state_capability):
            self.async_write_ha_state()
        return None

    @property
    def native_current_temperature(self) -> float | None:
        """Return the current temperature of the entity."""
        value = GoveeAPI_GetCachedStateValue(
            self.hass,
            self._entry_id,
            self._device_cfg.get("device"),
            "devices.capabilities.property",
            "sensorTemperature",
        )
        if value is None or value == "":
            return None
        if self.native_temperature_unit == UnitOfTemperature.CELSIUS:
            # value seems to be always Fahrenheit - calculate to °C if necessary
            value = (float(value) - 32) * 5 / 9
        return float(value)

    # Home Assistant before 2026.11 reads the old names; drop these once 2026.11 is the minimum version
    temperature_unit = native_temperature_unit
    target_temperature = native_target_temperature
    current_temperature = native_current_temperature
