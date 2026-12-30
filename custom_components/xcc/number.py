"""Number platform for XCC Heat Pump Controller integration."""

from __future__ import annotations

import logging
import math
from typing import Any

from homeassistant.components.number import (
    NumberEntity,
    NumberMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import XCCDataUpdateCoordinator
from .entity import async_add_discovered, is_writable_of_type
from .entity_helpers import in_latest_poll, number_step, register_scale

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up XCC number entities, now and as later polls bring new pages."""
    coordinator: XCCDataUpdateCoordinator = hass.data[DOMAIN][config_entry.entry_id]

    def candidates() -> dict[str, dict[str, Any]]:
        return {
            entity_id: entity_data
            for entity_id, entity_data in coordinator.data.get("numbers", {}).items()
            if is_writable_of_type(coordinator, entity_data, "number")
        }

    async_add_discovered(
        coordinator, config_entry, async_add_entities, candidates, XCCNumber
    )


class XCCNumber(CoordinatorEntity[XCCDataUpdateCoordinator], NumberEntity):
    # Opt in to modern entity naming: ``_attr_name`` is the feature name,
    # HA renders ``<device name> <entity name>`` with the device name as a
    # grey subtitle. See ``XCCEntity`` for the rationale.
    _attr_has_entity_name = True

    """Representation of an XCC number."""

    def __init__(
        self,
        coordinator: XCCDataUpdateCoordinator,
        entity_data: dict[str, Any],
    ) -> None:
        """Initialize the number."""
        super().__init__(coordinator)

        self._entity_data = entity_data
        self._prop = entity_data.get("prop", "").upper()
        self._entity_config = coordinator.get_entity_config(self._prop)

        # Generate entity ID and unique ID with proper xcc_ prefix
        base_entity_id = entity_data['entity_id']

        # Ensure xcc_ prefix is present
        if not base_entity_id.startswith('xcc_'):
            base_entity_id = f"xcc_{base_entity_id}"

        self._attr_unique_id = f"{coordinator.ip_address}_{base_entity_id}"
        self.entity_id = f"number.{base_entity_id}"

        # Set friendly name using coordinator's language-aware method
        friendly_name = coordinator._get_friendly_name(self._entity_config, self._prop)
        if friendly_name and friendly_name != self._prop:
            self._attr_name = friendly_name
        else:
            self._attr_name = entity_data.get(
                "friendly_name", entity_data.get("name", self._prop)
            )

        # Set number properties from descriptor with safe defaults
        # Handle None values from descriptor parser when XML doesn't specify min/max
        # Use Python's float limits for unlimited ranges
        import sys

        min_val = self._entity_config.get("min")
        max_val = self._entity_config.get("max")

        # Use full float range when limits are not specified
        self._attr_native_min_value = min_val if min_val is not None else -sys.float_info.max
        self._attr_native_max_value = max_val if max_val is not None else sys.float_info.max
        explicit_step = self._entity_config.get("step")
        self._scale = register_scale(self._entity_config)
        if self._scale != 1 and explicit_step is None:
            # Scaled values step by the digits the controller shows.
            self._attr_native_step = 10 ** -(self._entity_config.get("digits") or 0)
        else:
            self._attr_native_step = number_step(
                explicit_step,
                (entity_data.get("attributes") or {}).get("internal_name"),
            )

        # Log when using unlimited range for debugging
        if min_val is None or max_val is None:
            _LOGGER.debug(
                "Number entity %s using unlimited range: min=%s->%s, max=%s->%s",
                self.entity_id,
                min_val, "unlimited" if min_val is None else min_val,
                max_val, "unlimited" if max_val is None else max_val
            )

        # Set unit of measurement
        unit = self._entity_config.get("unit_en") or self._entity_config.get("unit", "")
        if unit:
            self._attr_native_unit_of_measurement = unit

        # Set mode based on step size
        # A slider only where the descriptor asked for a fine step; a step
        # read off the register format keeps the box (ranges are often open).
        if explicit_step is not None and explicit_step < 1:
            self._attr_mode = NumberMode.SLIDER
        else:
            self._attr_mode = NumberMode.BOX

        # Device info - use proper device assignment based on entity's page
        device_info = coordinator.get_device_info_for_entity(base_entity_id)
        self._attr_device_info = device_info

        # With has_entity_name=True, collapse to device-name-only if the
        # feature name equals the device name.
        if self._attr_name == device_info.get("name"):
            self._attr_name = None

    @property
    def native_value(self) -> float | None:
        """Return the entity value."""
        # Get current entity data from coordinator's processed data structure
        entity_id = self._entity_data["entity_id"]

        # Look in the numbers dictionary where coordinator stores number entity data
        numbers_data = self.coordinator.data.get("numbers", {})
        entity_data = numbers_data.get(entity_id)

        if entity_data:
            state = entity_data.get("state", "")
            try:
                value = float(state) / self._scale
                # Log value updates occasionally to verify regular updates
                import random

                if random.random() < 0.05:  # Log ~5% of value retrievals
                    import time

                    timestamp = time.strftime("%H:%M:%S")
                    _LOGGER.debug(
                        "📊 ENTITY VALUE UPDATE [%s]: %s = %s (number from coordinator numbers data)",
                        timestamp,
                        self.entity_id,
                        value,
                    )
                return value
            except (ValueError, TypeError):
                _LOGGER.warning(
                    "Could not convert state '%s' to float for number entity %s",
                    state,
                    entity_id,
                )
                return None
        else:
            # Fallback: try the entities list (for backward compatibility)
            for entity in self.coordinator.data.get("entities", []):
                if entity.get("entity_id") == entity_id:
                    state = entity.get("state", "")
                    try:
                        value = float(state) / self._scale
                        _LOGGER.debug(
                            "📊 FALLBACK: Found number value %s = %s in entities list",
                            entity_id,
                            value,
                        )
                        return value
                    except (ValueError, TypeError):
                        return None

        _LOGGER.debug("No data found for number entity %s in coordinator", entity_id)
        return None

    async def async_set_native_value(self, value: float) -> None:
        """Set new value."""
        try:
            # Validate input value
            if value is None:
                _LOGGER.error("❌ Cannot set number %s: value is None", self.name)
                raise HomeAssistantError("A numeric value is required")

            # The register holds the value in its own unit (W behind a kW field).
            raw_value = value * self._scale
            # NaN passes Home Assistant's min/max check: every comparison is false.
            if not math.isfinite(raw_value):
                raise HomeAssistantError(f"{value} is not a value XCC can store")
            str_value = str(raw_value)

            _LOGGER.debug(
                "🔢 Setting number %s (%s) to %s", self.name, self._prop, str_value
            )
            _LOGGER.debug("Entity data for %s: %s", self.name, self._entity_data)

            # Validate entity data
            if not self._entity_data:
                _LOGGER.error("❌ Cannot set number %s: no entity data available", self.name)
                raise HomeAssistantError("XCC entity data is unavailable")

            entity_id = self._entity_data.get("entity_id")
            if not entity_id:
                _LOGGER.error("❌ Cannot set number %s: no entity_id in entity data", self.name)
                raise HomeAssistantError("XCC entity identity is unavailable")

            # Use coordinator's set_entity_value method
            _LOGGER.debug("Calling coordinator.async_set_entity_value with entity_id=%s, value=%s", entity_id, str_value)
            success = await self.coordinator.async_set_entity_value(entity_id, str_value)

            if success:
                _LOGGER.debug("✅ Successfully set number %s to %s", self.name, value)
                # Note: coordinator already requests refresh, no need to do it again here
            else:
                _LOGGER.error("❌ Failed to set number %s to %s", self.name, value)
                raise HomeAssistantError("XCC did not confirm the requested number change")

        except HomeAssistantError:
            raise
        except Exception as err:
            _LOGGER.error("❌ Exception setting number %s to %s: %s", self.name, value, err)
            import traceback
            _LOGGER.debug("Full traceback: %s", traceback.format_exc())
            raise HomeAssistantError("Unable to complete the XCC number change") from err

    @property
    def available(self) -> bool:
        """Available while the last poll read the entity's value."""
        return self.coordinator.last_update_success and in_latest_poll(
            self.coordinator.data, self._entity_data["entity_id"]
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return additional state attributes."""
        attributes = {}

        # Add property name for debugging
        attributes["prop"] = self._prop
        attributes["page"] = self._entity_config.get("page", "Unknown")

        # Add range information
        attributes["min_value"] = self._attr_native_min_value
        attributes["max_value"] = self._attr_native_max_value
        attributes["step"] = self._attr_native_step

        # Add current raw state from numbers data
        entity_id = self._entity_data["entity_id"]
        numbers_data = self.coordinator.data.get("numbers", {})
        entity_data = numbers_data.get(entity_id)

        if entity_data:
            attributes["raw_state"] = entity_data.get("state", "Unknown")
        else:
            # Fallback to entities list
            for entity in self.coordinator.data.get("entities", []):
                if entity.get("entity_id") == entity_id:
                    attributes["raw_state"] = entity.get("state", "Unknown")
                    break
            else:
                attributes["raw_state"] = "Unknown"

        return attributes
