"""Switch platform for XCC Heat Pump Controller integration."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import XCCDataUpdateCoordinator
from .entity_helpers import is_undocumented_switch

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up XCC switch entities from a config entry."""
    coordinator: XCCDataUpdateCoordinator = hass.data[DOMAIN][config_entry.entry_id]

    # NEVER call async_config_entry_first_refresh() here — __init__ already ran it
    # before forwarding platforms. A second refresh re-fetches every page and, if it
    # races the per-page timeout (e.g. slow FVESOC1.XML), raises ConfigEntryNotReady
    # from within this forwarded platform, leaving switch entities unregistered
    # (stuck "unavailable"). Read the already-loaded coordinator.data directly.

    # Create switch entities using the coordinator's resolved type map.
    # get_entities_by_type("switch") reads from coordinator.entities which has
    # types correctly resolved from NAME attributes (e.g. _BOOL_i → switch),
    # unlike get_entity_type() which only checks descriptor configs.
    switches = []

    # Build a lookup from entity_id → full entity_data (for name, page, device, etc.)
    entity_data_by_id = {e["entity_id"]: e for e in coordinator.data.get("entities", [])}

    for entity_id, entity_meta in coordinator.get_entities_by_type("switch").items():
        entity_data = entity_data_by_id.get(entity_id)
        if entity_data is None:
            _LOGGER.debug("Switch entity %s has no matching entity_data, skipping", entity_id)
            continue
        switch = XCCSwitch(coordinator, entity_data)
        switches.append(switch)
        _LOGGER.debug("✅ Switch: %s | ID:%s", switch.name, entity_id)

    if switches:
        async_add_entities(switches)
        _LOGGER.info("Added %d XCC switch entities", len(switches))


class XCCSwitch(CoordinatorEntity[XCCDataUpdateCoordinator], SwitchEntity):
    # Opt in to modern entity naming: ``_attr_name`` is the feature name,
    # HA renders ``<device name> <entity name>`` with the device name as a
    # grey subtitle. See ``XCCEntity`` for the rationale.
    _attr_has_entity_name = True

    """Representation of an XCC switch."""

    def __init__(
        self,
        coordinator: XCCDataUpdateCoordinator,
        entity_data: dict[str, Any],
    ) -> None:
        """Initialize the switch."""
        super().__init__(coordinator)

        self._entity_data = entity_data
        self._prop = entity_data.get("prop", "").upper()
        self._entity_config = coordinator.get_entity_config(self._prop)

        # Generate entity ID and unique ID with proper xcc_ prefix
        # Normalize entity_id to avoid duplicates (replace hyphens with underscores)
        base_entity_id = entity_data['entity_id'].replace('-', '_')

        # Ensure xcc_ prefix is present
        if not base_entity_id.startswith('xcc_'):
            base_entity_id = f"xcc_{base_entity_id}"

        self._attr_unique_id = f"{coordinator.ip_address}_{base_entity_id}"
        self.entity_id = f"switch.{base_entity_id}"
        self._attr_entity_registry_enabled_default = not is_undocumented_switch(
            coordinator.entities.get(base_entity_id)
        )

        # Set friendly name using coordinator's language-aware method
        friendly_name = coordinator._get_friendly_name(self._entity_config, self._prop)
        if friendly_name and friendly_name != self._prop:
            self._attr_name = friendly_name
        else:
            self._attr_name = entity_data.get("friendly_name", entity_data.get("name", self._prop))

        # Device info - use proper device assignment based on entity's page
        device_info = coordinator.get_device_info_for_entity(base_entity_id)
        self._attr_device_info = device_info

        # With has_entity_name=True, collapse to device-name-only if the
        # feature name equals the device name.
        if self._attr_name == device_info.get("name"):
            self._attr_name = None

    @property
    def is_on(self) -> bool | None:
        """Return True if entity is on."""
        # Get current entity data from coordinator's processed data structure
        entity_id = self._entity_data["entity_id"]

        # Look in the switches dictionary where coordinator stores switch entity data
        switches_data = self.coordinator.data.get("switches", {})
        entity_data = switches_data.get(entity_id)

        if entity_data:
            state = entity_data.get("state", "").lower()
            result = None

            # Handle various boolean representations
            if state in ["1", "true", "on", "yes", "enabled", "active"]:
                result = True
            elif state in ["0", "false", "off", "no", "disabled", "inactive"]:
                result = False
            else:
                # Try to parse as integer
                try:
                    result = int(float(state)) != 0
                except (ValueError, TypeError):
                    result = None

            # Log value updates occasionally to verify regular updates
            if result is not None:
                import random
                if random.random() < 0.05:  # Log ~5% of value retrievals
                    import time
                    timestamp = time.strftime("%H:%M:%S")
                    status_icon = "🟢 ON" if result else "🔴 OFF"
                    _LOGGER.debug("📊 ENTITY VALUE UPDATE [%s]: %s = %s (switch from coordinator switches data)",
                               timestamp, self.entity_id, status_icon)

            return result
        else:
            # Fallback: try the entities list (for backward compatibility)
            for entity in self.coordinator.data.get("entities", []):
                if entity.get("entity_id") == entity_id:
                    state = entity.get("state", "").lower()
                    try:
                        result = int(float(state)) != 0 if state not in ["true", "false"] else state == "true"
                        _LOGGER.debug("📊 FALLBACK: Found switch value %s = %s in entities list", entity_id, result)
                        return result
                    except (ValueError, TypeError):
                        return None

        _LOGGER.debug("No data found for switch entity %s in coordinator", entity_id)
        return None

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the entity on."""
        await self._async_set_state(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the entity off."""
        await self._async_set_state(False)

    async def _async_set_state(self, state: bool) -> None:
        """Set the switch state."""
        try:
            # Convert boolean to appropriate value for XCC
            value = "1" if state else "0"

            _LOGGER.debug("🔘 Setting switch %s (%s) to %s", self.name, self._prop, value)

            # Use coordinator's set_entity_value method
            success = await self.coordinator.async_set_entity_value(
                self._entity_data["entity_id"],
                value
            )

            if success:
                _LOGGER.debug("Successfully set switch %s to %s", self.name, "ON" if state else "OFF")

                # IMMEDIATE STATE UPDATE: Update the entity's internal state immediately
                # This ensures the UI reflects the change instantly, regardless of coordinator refresh timing
                self._attr_is_on = state
                self.async_write_ha_state()  # Force Home Assistant to update the UI immediately

                # Request background data refresh to sync with device (non-blocking)
                await self.coordinator.async_request_refresh()
            else:
                _LOGGER.error("Failed to set switch %s to %s", self.name, "ON" if state else "OFF")
                raise HomeAssistantError("XCC did not confirm the requested switch change")

        except HomeAssistantError:
            raise
        except Exception as err:
            _LOGGER.error("Error setting switch %s: %s", self.name, err)
            raise HomeAssistantError("Unable to complete the XCC switch change") from err

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        return self.coordinator.last_update_success

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return additional state attributes."""
        attributes = {}

        # Add property name for debugging
        attributes["prop"] = self._prop
        attributes["page"] = self._entity_config.get("page", "Unknown")

        # Add current raw state from switches data
        entity_id = self._entity_data["entity_id"]
        switches_data = self.coordinator.data.get("switches", {})
        entity_data = switches_data.get(entity_id)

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
