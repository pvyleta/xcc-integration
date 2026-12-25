"""Sensor platform for XCC Heat Pump Controller integration."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfPower,
    UnitOfPressure,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import XCCDataUpdateCoordinator
from .entity_helpers import (
    format_entity_id_suffix,
    is_numeric_register,
    register_scale,
)
from .entity import XCCEntity, async_add_discovered

_LOGGER = logging.getLogger(__name__)

# Unit mapping from XCC to Home Assistant
UNIT_MAPPING = {
    "°C": UnitOfTemperature.CELSIUS,
    "K": UnitOfTemperature.KELVIN,
    "%": PERCENTAGE,
    "W": UnitOfPower.WATT,
    "kW": UnitOfPower.KILO_WATT,
    "kWh": UnitOfEnergy.KILO_WATT_HOUR,
    "V": UnitOfElectricPotential.VOLT,
    "A": UnitOfElectricCurrent.AMPERE,
    "Hz": UnitOfFrequency.HERTZ,
    "bar": UnitOfPressure.BAR,
    "Pa": "Pa",  # Pascal not available in this HA version
    "s": UnitOfTime.SECONDS,
    "min": UnitOfTime.MINUTES,
    "h": UnitOfTime.HOURS,
}

# Device class mapping based on unit or field name patterns
DEVICE_CLASS_MAPPING = {
    UnitOfTemperature.CELSIUS: SensorDeviceClass.TEMPERATURE,
    UnitOfTemperature.KELVIN: SensorDeviceClass.TEMPERATURE,
    UnitOfPower.WATT: SensorDeviceClass.POWER,
    UnitOfPower.KILO_WATT: SensorDeviceClass.POWER,
    UnitOfEnergy.KILO_WATT_HOUR: SensorDeviceClass.ENERGY,
    UnitOfElectricPotential.VOLT: SensorDeviceClass.VOLTAGE,
    UnitOfElectricCurrent.AMPERE: SensorDeviceClass.CURRENT,
    UnitOfFrequency.HERTZ: SensorDeviceClass.FREQUENCY,
    UnitOfPressure.BAR: SensorDeviceClass.PRESSURE,
    "Pa": SensorDeviceClass.PRESSURE,  # Pascal not available in this HA version
}

# State class mapping
STATE_CLASS_MAPPING = {
    SensorDeviceClass.TEMPERATURE: SensorStateClass.MEASUREMENT,
    SensorDeviceClass.POWER: SensorStateClass.MEASUREMENT,
    SensorDeviceClass.ENERGY: SensorStateClass.TOTAL_INCREASING,
    SensorDeviceClass.VOLTAGE: SensorStateClass.MEASUREMENT,
    SensorDeviceClass.CURRENT: SensorStateClass.MEASUREMENT,
    SensorDeviceClass.FREQUENCY: SensorStateClass.MEASUREMENT,
    SensorDeviceClass.PRESSURE: SensorStateClass.MEASUREMENT,
}


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up XCC sensor entities, now and as later polls bring new pages."""
    coordinator: XCCDataUpdateCoordinator = hass.data[DOMAIN][config_entry.entry_id]

    def candidates() -> dict[str, dict[str, Any]]:
        return coordinator.get_entities_by_type("sensor")

    async_add_discovered(
        coordinator, config_entry, async_add_entities, candidates, XCCSensor
    )


class XCCSensor(XCCEntity, SensorEntity):
    """Representation of an XCC sensor."""

    def __init__(
        self, coordinator: XCCDataUpdateCoordinator, entity_data: dict[str, Any]
    ) -> None:
        """Initialize the XCC sensor."""
        try:
            # IMPORTANT: entity_id must not be empty - this prevents "Entity data not found for " errors
            entity_id = entity_data.get("entity_id", "")
            if not entity_id:
                # Try to extract from other fields if entity_id is missing
                prop = entity_data.get("prop", "")
                if prop:
                    # Format entity ID properly with xcc_ prefix
                    entity_id_suffix = format_entity_id_suffix(prop)
                    entity_id = f"xcc_{entity_id_suffix}"
                    _LOGGER.warning(
                        "Missing entity_id in entity_data, generated from prop: %s",
                        entity_id,
                    )
                else:
                    raise ValueError(
                        f"No entity_id found in entity_data and no prop to generate from. Data keys: {list(entity_data.keys())}"
                    )



            # Create entity description
            description = self._create_entity_description(coordinator, entity_data)

            # Initialize parent class (XCCEntity handles the coordinator and entity setup)
            super().__init__(coordinator, entity_id, description)

            # Explicitly set entity_id to avoid HA's fallback of
            # slugify(device_name + friendly_name), which bakes the controller
            # IP address (part of the device name) into the entity_id.
            base_entity_id = entity_id.replace('-', '_')
            if not base_entity_id.startswith('xcc_'):
                base_entity_id = f"xcc_{base_entity_id}"
            self.entity_id = f"sensor.{base_entity_id}"

        except Exception as err:
            _LOGGER.error(
                "Error in XCCSensor.__init__ for %s: %s",
                entity_data.get("entity_id", "unknown"),
                err,
            )
            raise

    def _create_entity_description(
        self,
        coordinator: XCCDataUpdateCoordinator,
        entity_data: dict[str, Any],
    ) -> SensorEntityDescription:
        """Create entity description for the sensor."""
        entity_id = entity_data.get("entity_id", "")
        prop = entity_data.get("prop", "").upper()

        # Get entity config from descriptors
        entity_config = coordinator.get_entity_config(prop)

        # Get unit from descriptor or entity data
        xcc_unit = entity_config.get("unit") or entity_data.get("unit", "")
        ha_unit = UNIT_MAPPING.get(xcc_unit, xcc_unit) if xcc_unit else None

        # A numeric unit forces HA to coerce the state to float, so a non-numeric
        # value (datetime/string) raises ValueError on every read. Datetime fields
        # (NAME "..._DT_...", data_type "datetime", e.g. '01.01.1970 00:00') can
        # inherit a bogus unit from the CAS->h descriptor heuristic. Strip the unit
        # for non-numeric fields so they render as plain string sensors. Belt to the
        # descriptor-level fix — this also catches data-only fields like SCAS.
        # The coordinator's metadata nests the parsed entity under "data".
        raw_attributes = (entity_data.get("data") or entity_data).get("attributes") or {}
        data_types = {
            str(raw_attributes.get("data_type") or "").lower(),
            str(entity_config.get("data_type") or "").lower(),
        }
        if data_types & {"datetime", "date", "time", "string"}:
            ha_unit = None

        # Determine device class - prioritize descriptor information
        device_class = None

        # First, check if descriptor provides device class
        descriptor_device_class = entity_config.get("device_class")
        if descriptor_device_class:
            # Map string device class to HA device class enum
            device_class_mapping = {
                "temperature": SensorDeviceClass.TEMPERATURE,
                "power": SensorDeviceClass.POWER,
                "energy": SensorDeviceClass.ENERGY,
                "voltage": SensorDeviceClass.VOLTAGE,
                "current": SensorDeviceClass.CURRENT,
                "frequency": SensorDeviceClass.FREQUENCY,
                "pressure": SensorDeviceClass.PRESSURE,
            }
            device_class = device_class_mapping.get(descriptor_device_class)
            _LOGGER.debug(
                "Using device class from descriptor for %s: %s -> %s",
                prop,
                descriptor_device_class,
                device_class,
            )

        # Second, try unit-based device class
        elif ha_unit in DEVICE_CLASS_MAPPING:
            device_class = DEVICE_CLASS_MAPPING[ha_unit]
            _LOGGER.debug(
                "Using device class from unit for %s: %s -> %s",
                prop,
                ha_unit,
                device_class,
            )
        elif ha_unit is None and is_numeric_register(
            raw_attributes.get("internal_name"), entity_config.get("data_type")
        ):
            # Fallback for a number without a unit: field name patterns. With
            # a unit the unit decides ("%" on a *VYKON* prop is no power), and
            # a text or time register has no device class whatever its name.
            field_name_lower = entity_id.lower()
            if "temp" in field_name_lower or "teplota" in field_name_lower:
                device_class = SensorDeviceClass.TEMPERATURE
            elif "power" in field_name_lower or "vykon" in field_name_lower:
                device_class = SensorDeviceClass.POWER
            elif "energy" in field_name_lower or "energie" in field_name_lower:
                device_class = SensorDeviceClass.ENERGY
            elif "voltage" in field_name_lower or "napeti" in field_name_lower:
                device_class = SensorDeviceClass.VOLTAGE
            elif "current" in field_name_lower or "proud" in field_name_lower:
                device_class = SensorDeviceClass.CURRENT
            elif "pressure" in field_name_lower or "tlak" in field_name_lower:
                device_class = SensorDeviceClass.PRESSURE

            if device_class:
                _LOGGER.debug(
                    "Using device class from field name pattern for %s: %s",
                    prop,
                    device_class,
                )

        self._scale = register_scale(entity_config)

        # A mapped device class decides; otherwise the register type does.
        if data_types & {"datetime", "date", "time", "string"}:
            device_class = None
            state_class = None
        elif device_class in STATE_CLASS_MAPPING:
            state_class = STATE_CLASS_MAPPING[device_class]
        elif is_numeric_register(
            raw_attributes.get("internal_name"), entity_config.get("data_type")
        ):
            state_class = SensorStateClass.MEASUREMENT
        else:
            state_class = None

        # Get entity name using coordinator's language-aware method
        entity_name = coordinator._get_friendly_name(entity_config, prop)
        if not entity_name or entity_name == prop:
            entity_name = entity_data.get(
                "friendly_name", entity_data.get("name", prop)
            )

        # Debug logging for language preference
        friendly_name_en = entity_config.get("friendly_name_en")
        friendly_name_cs = entity_config.get("friendly_name")
        if friendly_name_cs and friendly_name_en and friendly_name_en != friendly_name_cs:
            _LOGGER.debug(
                "Sensor %s: Using language-aware name '%s' (Czech: '%s', English: '%s')",
                prop,
                entity_name,
                friendly_name_cs,
                friendly_name_en,
            )

        return SensorEntityDescription(
            key=entity_id,
            name=entity_name,
            native_unit_of_measurement=ha_unit,
            device_class=device_class,
            state_class=state_class,
        )

    @property
    def native_value(self) -> Any:
        """Return the native value of the sensor."""
        raw_value = self._get_current_value()
        converted_value = self._convert_value_for_ha(raw_value)
        if self._scale != 1:
            try:
                converted_value = float(raw_value) / self._scale
            except (TypeError, ValueError):
                pass

        # Log value retrieval for debugging (only occasionally to avoid spam)
        import random

        if random.random() < 0.01:  # Log ~1% of value retrievals
            _LOGGER.debug(
                "🔍 SENSOR VALUE RETRIEVAL: %s = %s (raw: %s)",
                self.entity_id,
                converted_value,
                raw_value,
            )

        return converted_value

    @property
    def native_unit_of_measurement(self) -> str | None:
        """Return the unit of measurement."""
        if hasattr(self.entity_description, "native_unit_of_measurement"):
            return self.entity_description.native_unit_of_measurement
        return self._get_unit_of_measurement()

    @property
    def state_class(self) -> SensorStateClass | None:
        """Return the state class."""
        if hasattr(self.entity_description, "state_class"):
            return self.entity_description.state_class
        return self._get_state_class()

    @property
    def device_class(self) -> SensorDeviceClass | None:
        """Return the device class."""
        if hasattr(self.entity_description, "device_class"):
            return self.entity_description.device_class
        return self._get_device_class()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return extra state attributes."""
        attrs = super().extra_state_attributes or {}

        # Safety check for _attributes
        if not hasattr(self, "_attributes") or not isinstance(self._attributes, dict):
            _LOGGER.warning(
                "XCCSensor %s missing or invalid _attributes, returning base attributes only",
                getattr(self, "entity_id_suffix", "unknown"),
            )
            return attrs

        # Add enum option text for enum sensors
        if self._attributes.get("data_type") == "enum":
            current_value = str(self.native_value)
            for option in self._attributes.get("options", []):
                if option["value"] == current_value:
                    # Always prefer English option text
                    option_text = option.get("text_en", option.get("text", ""))

                    if option_text:
                        attrs["option_text"] = option_text
                    break

        return attrs
