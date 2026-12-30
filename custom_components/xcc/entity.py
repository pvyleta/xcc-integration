"""Base entity for XCC Heat Pump Controller integration."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, LANGUAGE_ENGLISH
from .coordinator import XCCDataUpdateCoordinator
from .entity_helpers import (
    circuit_page_name,
    format_entity_id_suffix,
    in_latest_poll,
    qualify_circuit_name,
)

_LOGGER = logging.getLogger(__name__)


def async_add_discovered(
    coordinator: XCCDataUpdateCoordinator,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
    candidates: Callable[[], dict[str, dict[str, Any]]],
    build: Callable[[XCCDataUpdateCoordinator, dict[str, Any]], Entity],
) -> None:
    """Add a platform's entities now, and the new ones after every later poll.

    ``candidates`` maps the ``xcc_*`` id of each entity the platform owns to
    the data its class is built from. A page the controller did not answer
    during setup brings its entities with the first poll that reads it; before
    2.1 they were missing until the entry was reloaded.
    """
    added: set[str] = set()

    @callback
    def add_new() -> None:
        if not coordinator.data:
            return
        new = []
        for entity_id, entity_data in candidates().items():
            if entity_id in added:
                continue
            added.add(entity_id)
            try:
                new.append(build(coordinator, entity_data))
            except Exception:  # one bad entity must not cost the platform
                _LOGGER.exception("Cannot create XCC entity %s", entity_id)
        if new:
            async_add_entities(new)
            _LOGGER.debug("Added %d XCC %s entities", len(new), build.__name__)

    add_new()
    entry.async_on_unload(coordinator.async_add_listener(add_new))


def is_writable_of_type(
    coordinator: XCCDataUpdateCoordinator, entity_data: dict[str, Any], entity_type: str
) -> bool:
    """True when the descriptor makes ``entity_data`` a writable ``entity_type``."""
    prop = entity_data.get("prop", "").upper()
    return coordinator.get_entity_type(prop) == entity_type and coordinator.is_writable(prop)


class XCCEntity(CoordinatorEntity[XCCDataUpdateCoordinator]):
    """Base class for XCC entities."""

    # Opt in to Home Assistant's modern entity-naming scheme (HA 2022.7+).
    # With this flag set, ``self._attr_name`` is the *feature* name only
    # (e.g. "Actual heat water temperature") and HA composes the display
    # label by combining it with ``DeviceInfo.name`` — rendering the device
    # name as a grey subtitle in cards / more-info / history / voice. When
    # an entity represents the device itself, ``_attr_name`` is set to
    # ``None`` below so HA displays just the device name.
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: XCCDataUpdateCoordinator,
        entity_id: str,
        description: EntityDescription | None = None,
    ) -> None:
        """Initialize the XCC entity."""
        super().__init__(coordinator)

        self.entity_id_suffix = entity_id

        # IMPORTANT: Check for empty entity_id to provide better error messages
        if not entity_id or entity_id.strip() == "":
            raise ValueError(f"Entity ID cannot be empty. Received: '{entity_id}'")

        self._entity_data = coordinator.get_entity_data(entity_id)

        if not self._entity_data:
            # Provide more detailed error information for debugging
            available_entities = list(coordinator.entities.keys())[:10]  # Show first 10
            raise ValueError(
                f"Entity data not found for '{entity_id}'. Available entities (first 10): {available_entities}"
            )

        self._xcc_data = self._entity_data.get("data", {})
        _LOGGER.debug(
            "🔧 Entity init: %s | Structure:%s | XCC keys:%s",
            entity_id, {k: type(v).__name__ for k, v in self._entity_data.items()},
            list(self._xcc_data.keys()) if isinstance(self._xcc_data, dict) else type(self._xcc_data).__name__
        )

        self._attributes = self._xcc_data.get("attributes", {})

        # Ensure _attributes is always a dict
        if not isinstance(self._attributes, dict):
            _LOGGER.warning(
                "Entity %s has invalid attributes type: %s, using empty dict",
                entity_id,
                type(self._attributes),
            )
            self._attributes = {}

        # CRITICAL FIX: Add friendly names from descriptor config to attributes
        # The descriptor config contains friendly_name_en which is needed for proper entity naming
        descriptor_config = self._entity_data.get("descriptor_config", {})
        if descriptor_config:
            # Add friendly names from descriptor to attributes so _get_entity_name can access them
            if "friendly_name" in descriptor_config:
                self._attributes["friendly_name"] = descriptor_config["friendly_name"]
            if "friendly_name_en" in descriptor_config:
                self._attributes["friendly_name_en"] = descriptor_config["friendly_name_en"]

            # Add data type and element type information from descriptor config
            if "data_type" in descriptor_config:
                self._attributes["data_type"] = descriptor_config["data_type"]
            if "entity_type" in descriptor_config:
                # Map entity_type to element_type for consistency
                entity_type = descriptor_config["entity_type"]
                if entity_type == "number":
                    self._attributes["element_type"] = "INPUT"
                elif entity_type == "switch":
                    self._attributes["element_type"] = "SWITCH"
                elif entity_type == "select":
                    self._attributes["element_type"] = "SELECT"
                else:
                    self._attributes["element_type"] = "DISPLAY"



        # Set entity description if provided
        if description:
            self.entity_description = description

        # Generate unique ID
        self._attr_unique_id = f"{coordinator.ip_address}_{entity_id}"

        # Set device info based on entity's assigned device
        # Pass the parent link only when the device has one: HA reports even an
        # explicit via_device=None as deprecated.
        device_info = coordinator.get_device_info_for_entity(entity_id)
        self._attr_device_info = DeviceInfo(**device_info)

        # Set feature-level entity name (has_entity_name=True composes the
        # display label as "<device name> <entity name>"). If the derived
        # friendly name is identical to the device name, use None so the
        # card shows the device name alone rather than "Device Device".
        entity_name = self._get_entity_name()
        self._attr_name = None if entity_name == device_info.get("name") else entity_name

    def _get_entity_name(self) -> str:
        """Get the entity name based on language preference."""
        friendly_name_en = self._attributes.get("friendly_name_en", "")
        friendly_name_cz = self._attributes.get("friendly_name", "")
        field_name = self._attributes.get("field_name", "")

        # Get language preference from coordinator
        language_preference = getattr(self.coordinator, 'language', LANGUAGE_ENGLISH)

        # Check if we have real translations (from descriptor) or just formatted property names
        has_real_translations = bool(friendly_name_en and friendly_name_cz and friendly_name_en != friendly_name_cz)



        if language_preference == LANGUAGE_ENGLISH:
            # Prefer English, fallback to Czech, then field name, then entity ID
            if friendly_name_en:
                selected_name = friendly_name_en
                source = "english"
            elif friendly_name_cz and has_real_translations:
                selected_name = friendly_name_cz
                source = "czech"
            elif field_name:
                selected_name = field_name
                source = "field"
            else:
                selected_name = self.entity_id_suffix
                source = "entity_id"

        else:
            # Czech language preference
            if friendly_name_cz and has_real_translations:
                # Use Czech translation if it's a real translation (different from English)
                selected_name = friendly_name_cz
                source = "czech"
            elif friendly_name_en:
                # Use English name if available
                selected_name = friendly_name_en
                source = "english"
            elif field_name:
                # For entities without descriptors, use the original technical field name
                # This is more honest than a formatted version that looks like a translation
                selected_name = field_name
                source = "field"
            else:
                selected_name = self.entity_id_suffix
                source = "entity_id"

        selected_name = qualify_circuit_name(
            selected_name,
            field_name,
            circuit_page_name(getattr(self.coordinator, "entities", {}), field_name),
        )

        # Consolidated entity name selection log with attributes
        _LOGGER.debug(
            "🏷️ NAME: %s -> '%s' | Lang:%s | Source:%s | Translations:%s | Attrs:%s",
            self.entity_id_suffix, selected_name, language_preference,
            source, "yes" if has_real_translations else "no", list(self._attributes.keys())
        )

        return selected_name

    async def async_added_to_hass(self) -> None:
        """Run when entity is added to Home Assistant."""
        await super().async_added_to_hass()

        # Rename legacy IP-baked entity_ids (e.g. from deleted-entities restore
        # after the user removed and re-added the integration) to the clean
        # xcc_* form before any consumer reads self.entity_id.
        self._migrate_legacy_entity_id()


    def _migrate_legacy_entity_id(self) -> None:
        """Rename registry entity_id to the canonical xcc_* form if needed.

        When a config entry is removed, HA keeps the registry entry in
        ``deleted_entities``. On re-add, ``async_get_or_create`` restores the
        old ``entity_id`` (which, for pre-v1.15.6 installs, was slugified from
        ``device_name + friendly_name`` and therefore contained the controller
        IP). Any ``suggested_object_id`` the entity provides is ignored in that
        path, so we have to rename explicitly after the entity is added.

        Gated on ``coordinator.regenerate_entity_ids`` (set by
        ``async_setup_entry`` from the user-facing checkbox) so the rename
        only happens when the user explicitly opted in. Without the opt-in
        the legacy entity_id is left untouched and the recorder history
        keyed to that string is preserved.
        """
        if not getattr(self.coordinator, "regenerate_entity_ids", False):
            return
        try:
            registry = er.async_get(self.hass)
            current = self.entity_id
            if not current or "." not in current:
                return

            domain, _object_id = current.split(".", 1)
            suffix = self.entity_id_suffix or ""
            if not suffix.startswith("xcc_"):
                suffix = f"xcc_{suffix}"
            desired = f"{domain}.{suffix}"

            if current == desired:
                return

            if registry.async_get(current) is None:
                return

            if registry.async_get(desired) is not None:
                _LOGGER.debug(
                    "Cannot rename %s → %s: target entity_id already registered",
                    current, desired,
                )
                return

            _LOGGER.info(
                "🆔 Renaming legacy entity_id: %s → %s", current, desired
            )
            registry.async_update_entity(current, new_entity_id=desired)
        except Exception as e:
            _LOGGER.warning(
                "Failed to migrate entity_id for %s: %s", self.entity_id, e
            )

    @property
    def available(self) -> bool:
        """Available while the last poll read the entity's value."""
        return self.coordinator.last_update_success and in_latest_poll(
            self.coordinator.data, self.entity_id_suffix
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return extra state attributes."""
        # Get the original XCC property name from entity data
        xcc_prop = self._entity_data.get("prop", self.entity_id_suffix) if self._entity_data else self.entity_id_suffix

        # Get page information from entity data
        xcc_page = self._entity_data.get("page", "unknown") if self._entity_data else "unknown"

        attrs = {
            "xcc_field_name": xcc_prop,  # Use original XCC property name, not entity ID
            "xcc_page": xcc_page,  # Use page from entity data
            "xcc_data_type": self._attributes.get("data_type", "unknown"),
            "xcc_element_type": self._attributes.get("element_type", "unknown"),
        }

        # Add settable information from descriptor config
        descriptor_config = self._entity_data.get("descriptor_config", {}) if self._entity_data else {}
        if descriptor_config:
            attrs["xcc_settable"] = descriptor_config.get("writable", False)
        else:
            # For entities without descriptors, check if they're settable from raw attributes
            attrs["xcc_settable"] = self._attributes.get("is_settable", False)

        # Add settable indicator
        if "is_settable" in self._attributes:
            attrs["xcc_settable"] = self._attributes["is_settable"]

        # Add constraints for numeric fields
        if self._attributes.get("data_type") == "numeric":
            if "min_value" in self._attributes:
                attrs["xcc_min_value"] = self._attributes["min_value"]
            if "max_value" in self._attributes:
                attrs["xcc_max_value"] = self._attributes["max_value"]
            if "unit" in self._attributes:
                attrs["xcc_unit"] = self._attributes["unit"]

        # Add options for enum fields
        elif (
            self._attributes.get("data_type") == "enum"
            and "options" in self._attributes
        ):
            options = []
            for option in self._attributes["options"]:
                option_text = option.get("text_en", option.get("text", option["value"]))
                options.append(f"{option['value']}: {option_text}")
            attrs["xcc_options"] = options

        return attrs

    @callback
    def _handle_coordinator_update(self) -> None:
        """Handle updated data from the coordinator."""
        import logging

        _LOGGER = logging.getLogger(__name__)

        # Update entity data from coordinator
        self._entity_data = self.coordinator.get_entity_data(self.entity_id_suffix)
        if self._entity_data:
            self._xcc_data = self._entity_data["data"]
            self._attributes = self._xcc_data.get("attributes", {})


        else:
            _LOGGER.warning(
                "No entity data found for %s during coordinator update",
                self.entity_id_suffix,
            )

        super()._handle_coordinator_update()

    def _get_current_value(self) -> Any:
        """Get the current value from coordinator data."""
        import logging

        _LOGGER = logging.getLogger(__name__)

        entity_type = self._entity_data["type"]

        # Removed excessive debug logging for entity value retrieval

        # Debug coordinator data structure (only log once per update cycle to avoid spam)
        if hasattr(self.coordinator, "data") and self.coordinator.data:
            # Only log coordinator data keys once per update cycle
            if not hasattr(self.__class__, "_logged_coordinator_keys_for_update"):
                self.__class__._logged_coordinator_keys_for_update = set()

            update_id = id(self.coordinator.data)
            if update_id not in self.__class__._logged_coordinator_keys_for_update:
                _LOGGER.debug(
                    "Coordinator data keys: %s", list(self.coordinator.data.keys())
                )
                self.__class__._logged_coordinator_keys_for_update.add(update_id)

                # Clean up old entries to prevent memory leak
                if len(self.__class__._logged_coordinator_keys_for_update) > 5:
                    old_entries = list(
                        self.__class__._logged_coordinator_keys_for_update
                    )[:2]
                    for old_entry in old_entries:
                        self.__class__._logged_coordinator_keys_for_update.discard(
                            old_entry
                        )

            # Handle plural entity type names (sensors, switches, etc.)
            entity_type_plural = (
                f"{entity_type}s" if not entity_type.endswith("s") else entity_type
            )

            if entity_type_plural in self.coordinator.data:
                type_data = self.coordinator.data[entity_type_plural]
                # IMPORTANT: Only log this once per coordinator update to avoid log spam
                # Use a class variable to track if we've already logged this update cycle
                if not hasattr(self.__class__, "_logged_data_keys_for_update"):
                    self.__class__._logged_data_keys_for_update = set()

                update_id = id(
                    self.coordinator.data
                )  # Use data object ID as update identifier
                log_key = f"{entity_type_plural}_{update_id}"

                if log_key not in self.__class__._logged_data_keys_for_update:
                    _LOGGER.debug(
                        "Entity type '%s' data keys: %s",
                        entity_type_plural,
                        list(type_data.keys())
                        if isinstance(type_data, dict)
                        else type(type_data),
                    )
                    self.__class__._logged_data_keys_for_update.add(log_key)

                    # Clean up old entries to prevent memory leak (keep only last 5 updates)
                    if len(self.__class__._logged_data_keys_for_update) > 10:
                        # Remove oldest entries
                        old_entries = list(self.__class__._logged_data_keys_for_update)[
                            :5
                        ]
                        for old_entry in old_entries:
                            self.__class__._logged_data_keys_for_update.discard(
                                old_entry
                            )

                entity_data = (
                    type_data.get(self.entity_id_suffix)
                    if isinstance(type_data, dict)
                    else None
                )
                if entity_data:
                    state_value = entity_data.get("state")
                    # Log value updates occasionally to verify regular updates
                    import random

                    if (
                        random.random() < 0.05
                    ):  # Log ~5% of value retrievals (consistent with numbers/switches)
                        import time

                        timestamp = time.strftime("%H:%M:%S")
                        # Format value with unit if available
                        unit = entity_data.get("attributes", {}).get("unit", "")
                        value_display = (
                            f"{state_value} {unit}".strip()
                            if unit
                            else str(state_value)
                        )
                        _LOGGER.debug(
                            "📊 ENTITY VALUE UPDATE [%s]: %s = %s (sensor from coordinator data)",
                            timestamp,
                            self.entity_id,
                            value_display,
                        )
                    return state_value
                _LOGGER.debug(
                    "No entity data found for suffix '%s' in type '%s'",
                    self.entity_id_suffix,
                    entity_type_plural,
                )
                # Debug: show available keys
                if isinstance(type_data, dict) and type_data:
                    _LOGGER.debug(
                        "Available entity keys in %s: %s",
                        entity_type_plural,
                        list(type_data.keys())[:10],
                    )
            else:
                _LOGGER.debug(
                    "Entity type '%s' not found in coordinator data", entity_type_plural
                )
                _LOGGER.debug(
                    "Available coordinator data keys: %s",
                    list(self.coordinator.data.keys()),
                )
        else:
            _LOGGER.debug("No coordinator data available")

        _LOGGER.debug("❌ ENTITY VALUE: %s = None (no data found)", self.entity_id)
        return None

    def _convert_value_for_ha(self, value: Any) -> Any:
        """Convert XCC value to Home Assistant compatible value."""
        if value is None:
            return None

        data_type = self._attributes.get("data_type", "unknown")

        # Convert boolean values
        if data_type == "boolean":
            if isinstance(value, str):
                return value.lower() in ("1", "true", "on", "yes")
            return bool(value)

        # Convert numeric values
        if data_type == "numeric":
            try:
                # Try integer first
                if isinstance(value, str) and "." not in value:
                    return int(value)
                return float(value)
            except (ValueError, TypeError):
                return value

        # Return string values as-is
        return str(value) if value is not None else None

    def _get_unit_of_measurement(self) -> str | None:
        """Get unit of measurement for the entity."""
        return self._attributes.get("unit")

    def _get_device_class(self) -> str | None:
        """Get device class for the entity."""
        return self._attributes.get("device_class")

    def _get_state_class(self) -> str | None:
        """Get state class for the entity."""
        return self._attributes.get("state_class")



@callback
def async_regenerate_entity_ids(
    hass: HomeAssistant,
    config_entry_id: str,
    ip_address: str,
) -> dict[str, int]:
    """Force all this entry's registry entries onto the ``xcc_<suffix>`` form.

    Invoked from ``__init__.async_setup_entry`` when the user ticks the
    "Regenerate entity IDs" options toggle. Walks every registry entry owned
    by this config entry and:

    * Computes the canonical object_id ``xcc_<slug>`` from the entry's
      ``unique_id`` (which is always ``<ip>_<original-entity-id-suffix>``).
    * If the current entity_id doesn't match, renames it via
      ``async_update_entity(new_entity_id=…)``.
    * If the canonical target is already occupied by another entry, removes
      the current legacy entry instead — the canonical one is the one new
      entities will bind to, so the duplicate is the one to drop.

    Returns a small counters dict for logging.
    """
    registry = er.async_get(hass)
    entries = er.async_entries_for_config_entry(registry, config_entry_id)
    prefix = f"{ip_address}_"

    stats = {"scanned": 0, "renamed": 0, "removed": 0, "skipped": 0}

    for entry in entries:
        stats["scanned"] += 1
        uid = entry.unique_id or ""
        if not uid.startswith(prefix):
            stats["skipped"] += 1
            continue

        suffix = uid[len(prefix):]
        if not suffix.startswith("xcc_"):
            suffix = f"xcc_{format_entity_id_suffix(suffix)}"
        desired = f"{entry.domain}.{suffix}"

        if entry.entity_id == desired:
            stats["skipped"] += 1
            continue

        existing = registry.async_get(desired)
        if existing is not None and existing.entity_id != entry.entity_id:
            _LOGGER.info(
                "🧹 Removing legacy duplicate %s (canonical %s already registered)",
                entry.entity_id, desired,
            )
            registry.async_remove(entry.entity_id)
            stats["removed"] += 1
            continue

        _LOGGER.info(
            "🆔 Regenerating entity_id: %s → %s", entry.entity_id, desired
        )
        registry.async_update_entity(entry.entity_id, new_entity_id=desired)
        stats["renamed"] += 1

    return stats
