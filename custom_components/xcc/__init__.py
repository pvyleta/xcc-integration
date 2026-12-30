"""The XCC Heat Pump Controller integration."""

from __future__ import annotations

import asyncio
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady

from .const import (
    CONF_CLEAN_UP_ENTITIES,
    CONF_ENTITY_TYPE,
    CONF_REGENERATE_ENTITY_IDS,
    DEFAULT_ENTITY_TYPE,
    DOMAIN,
    ENTITY_TYPE_INTEGRATION,
    PLATFORMS,
)
from .coordinator import XCCDataUpdateCoordinator
from .entity import async_regenerate_entity_ids
from .entity_helpers import is_undocumented_switch, zone_climate_key, zone_climates

_LOGGER = logging.getLogger(__name__)

# Supported platforms
PLATFORMS_TO_SETUP = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.SWITCH,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.BUTTON,
    Platform.TIME,
    Platform.CLIMATE,
]


# Platforms built on XCCEntity, whose registry names older versions overwrote.
_NAME_WRITTEN_DOMAINS = (Platform.SENSOR, Platform.BINARY_SENSOR, Platform.BUTTON)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up XCC Heat Pump Controller from a config entry."""
    # Log integration version for debugging
    from .const import VERSION
    from homeassistant.helpers import device_registry as dr

    _LOGGER.info(
        "Setting up XCC integration v%s for %s", VERSION, entry.data.get("ip_address")
    )
    _LOGGER.debug("Setting up XCC integration for %s", entry.data.get("ip_address"))

    # Create data update coordinator
    coordinator = XCCDataUpdateCoordinator(hass, entry)

    # Store coordinator in hass data BEFORE first refresh
    # This allows the coordinator to be accessed during setup
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = coordinator

    # Fetch initial data BEFORE setting up platforms
    # This ensures data is available when entities are created
    # If this fails, we raise ConfigEntryNotReady to retry later
    try:
        _LOGGER.debug("Performing initial data fetch before platform setup")
        await coordinator.async_config_entry_first_refresh()
        _LOGGER.info("✅ Initial data fetch successful")
    except asyncio.TimeoutError as err:
        _LOGGER.error("Timeout during initial data fetch: %s", err)
        # Clean up coordinator from hass data
        hass.data[DOMAIN].pop(entry.entry_id)
        raise ConfigEntryNotReady(f"Timeout fetching initial data: {err}") from err
    except asyncio.CancelledError as err:
        hass.data[DOMAIN].pop(entry.entry_id)
        task = asyncio.current_task()
        if task is not None and task.cancelling():
            # Home Assistant is stopping this setup: no retry.
            raise
        # A stray one from inside a request; newer cores handle it themselves.
        raise ConfigEntryNotReady("Request cancelled during initial data fetch") from err
    except ConfigEntryAuthFailed:
        # Home Assistant asks for the credentials again (config flow reauth).
        hass.data[DOMAIN].pop(entry.entry_id)
        raise
    except Exception as err:
        _LOGGER.error("Error during initial data fetch: %s", err)
        # Clean up coordinator from hass data
        hass.data[DOMAIN].pop(entry.entry_id)
        raise ConfigEntryNotReady(f"Error fetching initial data: {err}") from err

    # Register the main XCC controller device BEFORE setting up platforms:
    # sub-devices link to it by its registry id.
    device_registry = dr.async_get(hass)
    if coordinator.device_info:
        _LOGGER.debug("Registering main XCC controller device in device registry")
        main_device = device_registry.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers=coordinator.device_info["identifiers"],
            name=coordinator.device_info["name"],
            manufacturer=coordinator.device_info["manufacturer"],
            model=coordinator.device_info["model"],
            sw_version=coordinator.device_info.get("sw_version"),
            configuration_url=coordinator.device_info.get("configuration_url"),
        )
        coordinator.set_main_device_id(main_device.id)
        _LOGGER.info("✅ Main XCC controller device registered")
    else:
        _LOGGER.warning("⚠️  Coordinator device_info not available, device registration skipped")

    # Get entity type preference from config
    entity_type = entry.data.get(CONF_ENTITY_TYPE, DEFAULT_ENTITY_TYPE)
    _LOGGER.info("XCC integration configured for %s entities", entity_type)

    # Did the user opt in to entity-ID regeneration? The flag can live in
    # either ``entry.data`` (checkbox on the initial user step) or
    # ``entry.options`` (later toggle in Configure). Either turns both the
    # registry-wide sweep below AND the per-entity migration in
    # ``XCCEntity._migrate_legacy_entity_id`` on for this setup only.
    should_regenerate = bool(
        entry.data.get(CONF_REGENERATE_ENTITY_IDS)
        or entry.options.get(CONF_REGENERATE_ENTITY_IDS)
    )
    # Stash on the coordinator so entities can read it during
    # ``async_added_to_hass`` (platform setup below) without another lookup.
    # Entities must consult this attribute rather than the entry flags, which
    # we clear below to make the regeneration a one-shot operation.
    coordinator.regenerate_entity_ids = should_regenerate

    if should_regenerate:
        stats = async_regenerate_entity_ids(
            hass, entry.entry_id, entry.data.get("ip_address", "")
        )
        _LOGGER.info("🧹 Regenerated entity IDs for %s: %s", entry.title, stats)
        # Clear the one-shot flag(s) *before* wiring the update listener so
        # async_update_entry doesn't cascade into a reload of the entry we
        # are still setting up.
        if entry.data.get(CONF_REGENERATE_ENTITY_IDS):
            hass.config_entries.async_update_entry(
                entry,
                data={**entry.data, CONF_REGENERATE_ENTITY_IDS: False},
            )
        if entry.options.get(CONF_REGENERATE_ENTITY_IDS):
            hass.config_entries.async_update_entry(
                entry,
                options={**entry.options, CONF_REGENERATE_ENTITY_IDS: False},
            )

    if entry.minor_version < 3 and coordinator.last_poll_complete:
        # Only on a complete poll: the switches of a page that failed are not
        # known yet, so they would stay enabled. And before the update listener
        # exists, so the version bump does not reload the entry being set up.
        _disable_undocumented_switches(hass, entry, coordinator)
        hass.config_entries.async_update_entry(entry, minor_version=3)

    # Entities of pages that are no longer read: once after the upgrade to
    # 2.1 (which reads the pages the controller reports in use, not every page
    # with an icon), and after each change of the page choice in Configure.
    # Only on a complete poll: a page that merely failed keeps its entities.
    if entry.minor_version < 4 or entry.options.get(CONF_CLEAN_UP_ENTITIES):
        if coordinator.last_poll_complete:
            _remove_entities_no_longer_read(hass, entry, coordinator)
            if entry.options.get(CONF_CLEAN_UP_ENTITIES):
                hass.config_entries.async_update_entry(
                    entry,
                    options={
                        k: v
                        for k, v in entry.options.items()
                        if k != CONF_CLEAN_UP_ENTITIES
                    },
                )
            hass.config_entries.async_update_entry(entry, minor_version=4)

    # Register an update listener so that later changes to the options
    # (e.g. the user toggling the regenerate flag again) trigger a reload.
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    # Set up integration platforms (sensors, binary_sensors, etc.)
    # Only do this AFTER we have successfully fetched initial data AND registered the main device
    _LOGGER.debug("Setting up integration entities")
    _LOGGER.info("Setting up platforms: %s", [p.value for p in PLATFORMS_TO_SETUP])
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS_TO_SETUP)

    _LOGGER.info("✅ XCC integration setup complete for %s", entry.data.get("ip_address"))

    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Bring an entry created by an older version up to date."""
    if entry.version > 1:
        return False  # created by a newer version

    if entry.minor_version < 2:
        # Up to 1.16 every start wrote the computed name of each sensor,
        # binary sensor and button into the registry's ``name`` field, the
        # user's rename. A rename never survived a restart, so nothing stored
        # there is the user's choice; left in place it would also hide every
        # later name change. Clear it once.
        from homeassistant.helpers import entity_registry as er

        registry = er.async_get(hass)
        cleared = 0
        for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
            if entity.name is not None and entity.domain in _NAME_WRITTEN_DOMAINS:
                registry.async_update_entity(entity.entity_id, name=None)
                cleared += 1
        _LOGGER.info("Cleared %d registry names written by older versions", cleared)
        hass.config_entries.async_update_entry(entry, minor_version=2)

    # Minor version 3 is reached in async_setup_entry, after the first poll.
    return True


# Entities that are no controller prop: binary_sensor.py creates them always.
_FIXED_ENTITIES = ("xcc_data_incomplete", "xcc_system_fault")


def _remove_entities_no_longer_read(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: XCCDataUpdateCoordinator
) -> None:
    """Remove registry entries no page read now stands behind.

    Also the old entity of a prop that changed platform (a schedule time was
    a text sensor before 2.1). A removed entity returns under its
    ``xcc_*`` entity_id once its page is read again; the user's own entity_id,
    name and area may not.
    """
    from homeassistant.helpers import entity_registry as er

    prefix = f"{coordinator.ip_address}_"
    registry = er.async_get(hass)
    removed = 0
    thermostats = {zone_climate_key(z) for z in zone_climates(coordinator.data)}
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        key = entity.unique_id.removeprefix(prefix)
        if key in _FIXED_ENTITIES:
            continue
        if entity.domain == Platform.CLIMATE:
            # A zone thermostat is no prop: it stands on the zone's entities.
            if key not in thermostats:
                registry.async_remove(entity.entity_id)
                removed += 1
            continue
        meta = coordinator.entities.get(key)
        if meta is None or meta.get("type") != entity.domain:
            registry.async_remove(entity.entity_id)
            removed += 1
    if removed:
        _LOGGER.info(
            "Removed %d entities of pages the integration no longer reads", removed
        )


def _disable_undocumented_switches(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: XCCDataUpdateCoordinator
) -> None:
    """Disable, once, the switches older versions registered without a descriptor.

    New ones are created disabled (``XCCSwitch``); this covers the ones already
    in the registry. Until 2.0.0 most of them could not write at all, now each
    writes its register, and nothing says what those registers do. The user
    can enable any of them again.
    """
    from homeassistant.helpers import entity_registry as er

    prefix = f"{coordinator.ip_address}_"
    registry = er.async_get(hass)
    disabled = 0
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.domain != Platform.SWITCH or entity.disabled_by is not None:
            continue
        meta = coordinator.entities.get(entity.unique_id.removeprefix(prefix))
        if is_undocumented_switch(meta):
            registry.async_update_entity(
                entity.entity_id, disabled_by=er.RegistryEntryDisabler.INTEGRATION
            )
            disabled += 1
    if disabled:
        _LOGGER.info(
            "Disabled %d switches the controller's pages do not describe; "
            "enable the ones you use under the device's entities",
            disabled,
        )


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload the config entry when its options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    _LOGGER.debug("Unloading XCC integration for %s", entry.data.get("ip_address"))

    # Get coordinator and entity type
    coordinator = hass.data[DOMAIN][entry.entry_id]
    entity_type = entry.data.get(CONF_ENTITY_TYPE, DEFAULT_ENTITY_TYPE)

    unload_ok = True

    # Unload integration platforms
    _LOGGER.debug("Unloading integration entities")
    unload_ok = await hass.config_entries.async_unload_platforms(
        entry, PLATFORMS_TO_SETUP
    )

    # Clean up coordinator resources
    try:
        await coordinator.async_shutdown()
    except Exception as err:
        _LOGGER.error("Error shutting down coordinator: %s", err)

    # Remove coordinator from hass data
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id)

    return unload_ok
