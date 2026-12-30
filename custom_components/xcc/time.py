"""Time platform: the controller's hh:mm settings and weekly schedules."""

from __future__ import annotations

from datetime import time
from typing import Any

from homeassistant.components.time import TimeEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import XCCDataUpdateCoordinator
from .entity import XCCEntity, async_add_discovered
from .entity_helpers import parse_register_time


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up XCC time entities, now and as later polls bring new pages."""
    coordinator: XCCDataUpdateCoordinator = hass.data[DOMAIN][config_entry.entry_id]

    def candidates() -> dict[str, dict[str, Any]]:
        return coordinator.get_entities_by_type("time")

    async_add_discovered(
        coordinator, config_entry, async_add_entities, candidates, XCCTime
    )


class XCCTime(XCCEntity, TimeEntity):
    """One hh:mm register: a schedule slot, a start time, a duration under 24 h."""

    def __init__(
        self, coordinator: XCCDataUpdateCoordinator, entity_data: dict[str, Any]
    ) -> None:
        entity_id = entity_data["entity_id"]
        super().__init__(coordinator, entity_id)
        self.entity_id = f"time.{entity_id}"

    @property
    def native_value(self) -> time | None:
        parsed = parse_register_time(self._get_current_value())
        return time(*parsed) if parsed else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Add what the register holds when it is no time of day (``24:00``)."""
        attributes = super().extra_state_attributes
        raw = self._get_current_value()
        if raw not in (None, "") and parse_register_time(raw) is None:
            attributes["xcc_register_value"] = str(raw)
        return attributes

    async def async_set_value(self, value: time) -> None:
        """Write the time to the register it was read from."""
        if not await self.coordinator.async_set_entity_value(
            self.entity_id_suffix, value.strftime("%H:%M")
        ):
            raise HomeAssistantError(
                f"The XCC controller did not accept {value:%H:%M} for {self.entity_id}"
            )
