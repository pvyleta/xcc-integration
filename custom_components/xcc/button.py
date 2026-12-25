"""Support for XCC button entities."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import XCCDataUpdateCoordinator
from .entity import XCCEntity, async_add_discovered

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up XCC button entities, now and as later polls bring new pages."""
    coordinator: XCCDataUpdateCoordinator = hass.data[DOMAIN][config_entry.entry_id]

    def candidates() -> dict[str, dict[str, Any]]:
        return {
            entity_id: entity_data
            for entity_id, entity_data in coordinator.data.get("buttons", {}).items()
            if coordinator.get_entity_type(entity_data.get("prop", "").upper()) == "button"
        }

    async_add_discovered(
        coordinator, config_entry, async_add_entities, candidates, XCCButton
    )


class XCCButton(XCCEntity, ButtonEntity):
    """Representation of an XCC button entity."""

    def __init__(self, coordinator: XCCDataUpdateCoordinator, entity_data: dict[str, Any]) -> None:
        """Initialize the XCC button."""
        # Extract entity_id from entity_data for XCCEntity base class
        entity_id = entity_data.get("entity_id", "")
        if not entity_id:
            raise ValueError(f"Button entity_data missing entity_id: {entity_data}")

        super().__init__(coordinator, entity_id)

        # Store entity_data for button-specific functionality
        self._entity_data = entity_data

        # Explicit, like every other platform: otherwise HA slugs the device
        # and feature names into the entity_id.
        self.entity_id = f"button.{entity_id}"

        # Button-specific attributes
        self._attr_entity_category = None  # Buttons are typically configuration entities

        # What a press writes: the value of the descriptor's <button> element.
        # Taken from this entity's own descriptor entry: several buttons can
        # share one prop.
        meta = coordinator.get_entity_data(entity_id) or {}
        self._button_value = (meta.get("descriptor_config") or {}).get("value")
        
        _LOGGER.debug(
            "🔘 Button entity created: %s | Value: %s",
            self.entity_id, self._button_value
        )

    async def async_press(self) -> None:
        """Handle the button press."""
        prop = self._entity_data.get("prop", "").upper()
        
        _LOGGER.debug("🔘 Button pressed: %s (prop: %s)", self.name, prop)
        
        try:
            # Use the button value if specified, otherwise use a default action value
            value = self._button_value if self._button_value is not None else "1"
            
            success = await self.coordinator.async_set_entity_value(
                self._entity_data["entity_id"], value
            )
            
            if success:
                _LOGGER.debug("✅ Button action successful: %s = %s", prop, value)
                # Trigger coordinator refresh to get updated state
                await self.coordinator.async_request_refresh()
            else:
                _LOGGER.error("❌ Button action failed: %s", prop)
                raise HomeAssistantError("XCC did not confirm the requested button action")
                
        except HomeAssistantError:
            raise
        except Exception as e:
            _LOGGER.error("❌ Error executing button action for %s: %s", prop, e)
            raise HomeAssistantError("Unable to complete the XCC button action") from e

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        # Buttons are available if coordinator is available and the entity data exists
        if not self.coordinator.last_update_success:
            return False

        # Check if the entity exists in coordinator data using entity_id
        entity_id = self._entity_data.get("entity_id", "")
        return self.coordinator.get_entity_data(entity_id) is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return additional state attributes."""
        attributes = super().extra_state_attributes or {}
        
        # Add button-specific attributes
        if self._button_value is not None:
            attributes["button_value"] = self._button_value
        
        # Add action description based on button type
        prop = self._entity_data.get("prop", "").upper()
        if "FLASH" in prop:
            if "10" in str(self._button_value) or "11" in str(self._button_value) or "12" in str(self._button_value):
                attributes["action_type"] = "save_configuration"
            elif "1" in str(self._button_value) or "2" in str(self._button_value) or "3" in str(self._button_value):
                attributes["action_type"] = "load_configuration"
            elif "20" in str(self._button_value) or "21" in str(self._button_value) or "22" in str(self._button_value):
                attributes["action_type"] = "delete_configuration"
            else:
                attributes["action_type"] = "system_action"
        else:
            attributes["action_type"] = "control_action"
        
        return attributes

    @property
    def icon(self) -> str | None:
        """Return the icon for this button."""
        prop = self._entity_data.get("prop", "").upper()
        
        # Icon based on button function
        if "FLASH" in prop:
            if "10" in str(self._button_value) or "11" in str(self._button_value) or "12" in str(self._button_value):
                return "mdi:content-save"  # Save
            elif "1" in str(self._button_value) or "2" in str(self._button_value) or "3" in str(self._button_value):
                return "mdi:upload"  # Load
            elif "20" in str(self._button_value) or "21" in str(self._button_value) or "22" in str(self._button_value):
                return "mdi:delete"  # Delete
            else:
                return "mdi:cog"  # System
        else:
            return "mdi:gesture-tap-button"  # Generic button
