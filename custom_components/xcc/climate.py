"""Climate platform: one thermostat per room zone (MZO).

A zone's settings stay available as their own entities (requested temperature
as a number, the zone switch, the mode select). The thermostat only combines
them: it reads the same polled values and writes through the same registers,
so it holds no state of its own.
"""

from __future__ import annotations

import math
from typing import Any

from homeassistant.components.climate import (
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import ATTR_TEMPERATURE, PRECISION_TENTHS, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import XCCDataUpdateCoordinator
from .entity import async_add_discovered
from .entity_helpers import (
    ZONE_COOLING,
    ZONE_CURRENT,
    ZONE_MODE,
    ZONE_SWITCH,
    ZONE_TARGET,
    ZONE_VALVE,
    zone_climate_key,
    zone_climates,
    zone_label,
    zone_value,
)

# The controller publishes no limits for the requested temperature.
MIN_TEMP = 5.0
MAX_TEMP = 35.0

# Values of the zone's mode register (mzona.xml: Heating, Cooling, Automatic).
_MODE_OF_REGISTER = {"0": HVACMode.HEAT, "1": HVACMode.COOL, "2": HVACMode.AUTO}
_REGISTER_OF_MODE = {mode: value for value, mode in _MODE_OF_REGISTER.items()}


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up a thermostat for every room zone read, now and after later polls."""
    coordinator: XCCDataUpdateCoordinator = hass.data[DOMAIN][config_entry.entry_id]

    def candidates() -> dict[str, dict[str, Any]]:
        return {
            zone_climate_key(zone): {"zone": zone}
            for zone in zone_climates(coordinator.data)
        }

    async_add_discovered(
        coordinator, config_entry, async_add_entities, candidates, XCCZoneClimate
    )


def _number(value: str | None) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _is_on(value: str | None) -> bool | None:
    number = _number(value)
    return None if number is None else number != 0


class XCCZoneClimate(CoordinatorEntity[XCCDataUpdateCoordinator], ClimateEntity):
    """Thermostat of one room zone."""

    _attr_has_entity_name = True
    # Temperatures under both names: Home Assistant 2026.12 renamed them to
    # native_* and drops the old ones in 2027.11, older versions know only the
    # old ones. A class with both gets no deprecation warning.
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_precision = PRECISION_TENTHS
    # The step of the card's buttons; a service call may set any tenth.
    _attr_target_temperature_step = 0.5
    _attr_min_temp = MIN_TEMP
    _attr_max_temp = MAX_TEMP
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )
    _enable_turn_on_off_backwards_compatibility = False

    def __init__(
        self, coordinator: XCCDataUpdateCoordinator, entity_data: dict[str, Any]
    ) -> None:
        super().__init__(coordinator)
        self._zone: int = entity_data["zone"]
        key = zone_climate_key(self._zone)
        self._attr_unique_id = f"{coordinator.ip_address}_{key}"
        self.entity_id = f"climate.{key}"
        self._attr_name = zone_label(coordinator.entities, self._zone)
        # The zone's device, through one of the entities it is built from.
        self._attr_device_info = coordinator.get_device_info_for_entity(
            self._key(ZONE_TARGET)
        )

    def _key(self, suffix: str) -> str:
        return f"{zone_climate_key(self._zone)}_{suffix}"

    def _value(self, suffix: str) -> str | None:
        return zone_value(self.coordinator.data, self._zone, suffix)

    @property
    def available(self) -> bool:
        # Not while the zone's page is not read, or the zone is no longer run
        # by room temperature: the controller would not use what is written.
        return self.coordinator.last_update_success and self._zone in zone_climates(
            self.coordinator.data
        )

    @property
    def _cooling_configured(self) -> bool:
        return bool(_is_on(self._value(ZONE_COOLING)))

    @property
    def hvac_modes(self) -> list[HVACMode]:
        if self._cooling_configured:
            return [HVACMode.OFF, HVACMode.HEAT, HVACMode.COOL, HVACMode.AUTO]
        return [HVACMode.OFF, HVACMode.HEAT]

    @property
    def hvac_mode(self) -> HVACMode | None:
        switched_on = _is_on(self._value(ZONE_SWITCH))
        if switched_on is None:
            return None
        if not switched_on:
            return HVACMode.OFF
        if not self._cooling_configured:
            return HVACMode.HEAT
        number = _number(self._value(ZONE_MODE))
        return None if number is None else _MODE_OF_REGISTER.get(str(int(number)))

    @property
    def hvac_action(self) -> HVACAction | None:
        mode = self.hvac_mode
        if mode is None:
            return None
        if mode is HVACMode.OFF:
            return HVACAction.OFF
        valve = _number(self._value(ZONE_VALVE))
        if valve is None:
            return None
        if valve <= 0:
            return HVACAction.IDLE
        if mode is HVACMode.HEAT:
            return HVACAction.HEATING
        if mode is HVACMode.COOL:
            return HVACAction.COOLING
        # Automatic: the controller does not publish which way it is running.
        return None

    @property
    def native_current_temperature(self) -> float | None:
        return _number(self._value(ZONE_CURRENT))

    @property
    def native_target_temperature(self) -> float | None:
        return _number(self._value(ZONE_TARGET))

    current_temperature = native_current_temperature
    target_temperature = native_target_temperature

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"valve_opening": _number(self._value(ZONE_VALVE))}

    async def _write(self, suffix: str, value: str) -> None:
        if not await self.coordinator.async_set_entity_value(self._key(suffix), value):
            raise HomeAssistantError(
                f"XCC did not confirm the change of {self._key(suffix)}"
            )

    async def async_set_temperature(self, **kwargs: Any) -> None:
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if temperature is None or not math.isfinite(temperature):
            raise HomeAssistantError("A temperature is required")
        mode = kwargs.get("hvac_mode")
        if mode is not None:
            await self.async_set_hvac_mode(mode)
        await self._write(ZONE_TARGET, str(float(temperature)))

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode not in self.hvac_modes:
            raise HomeAssistantError(f"This zone has no mode {hvac_mode}")
        if hvac_mode is HVACMode.OFF:
            await self._write(ZONE_SWITCH, "0")
            return
        # Always sent, never skipped on what the last poll held: the refresh
        # after a write is debounced, so that value may be older than the
        # previous command. The mode first: the zone then starts in it.
        # A mode register that was not read fails here, before the switch:
        # the zone must not start in a mode nobody asked for.
        if self._cooling_configured:
            await self._write(ZONE_MODE, _REGISTER_OF_MODE[hvac_mode])
        await self._write(ZONE_SWITCH, "1")

    async def async_turn_on(self) -> None:
        """Switch the zone on in the mode the controller holds."""
        await self._write(ZONE_SWITCH, "1")

    async def async_turn_off(self) -> None:
        await self._write(ZONE_SWITCH, "0")
