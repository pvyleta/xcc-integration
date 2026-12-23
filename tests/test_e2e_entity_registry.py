"""End to end: entity ids, registry names and sensor state classes."""

from __future__ import annotations

import pytest

pytest.importorskip("homeassistant")
pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.helpers import entity_registry as er  # noqa: E402

from tests.ha_harness import (  # noqa: E402, F401
    fail_if_any,
    fake_controller,
    registry_entries,
    xcc_id,
    xcc_setup,
)

pytestmark = pytest.mark.asyncio

NUMERIC_REGISTERS = ("_REAL_", "_INT_", "_USINT_", "_UINT_", "_UDINT_")
NON_NUMERIC_REGISTERS = ("_STRING", "_DT_", "_BOOL_")
NON_NUMERIC_DATA_TYPES = {"time", "date", "string", "datetime", "bool"}


# --- E. Entity ids and names ------------------------------------------------


async def test_every_entity_id_is_the_xcc_prop(hass, xcc_setup):
    """``<domain>.xcc_<prop>`` for every platform, whatever the entity is called."""
    entry, _, _ = await xcc_setup()
    wrong = [
        f"{e.entity_id} (expected {e.domain}.{xcc_id(e)})"
        for e in registry_entries(hass, entry)
        if e.entity_id != f"{e.domain}.{xcc_id(e)}"
        # The two diagnostics are not controller props; their ids are fixed.
        and e.entity_id
        not in ("binary_sensor.xcc_data_incomplete", "binary_sensor.xcc_system_fault")
    ]
    fail_if_any(wrong, "entities without the canonical entity_id")


async def test_setup_leaves_the_user_name_field_empty(hass, xcc_setup):
    """``name`` in the registry is the user's rename; the integration must not fill it."""
    entry, _, _ = await xcc_setup()
    named = [
        f"{e.entity_id}: {e.name!r}"
        for e in registry_entries(hass, entry)
        if e.name is not None
    ]
    fail_if_any(named, "registry entries got a user name from the integration")


@pytest.mark.parametrize(
    "entity_id",
    [
        "sensor.xcc_fvestats_menic_battery_soc",
        "select.xcc_fve_usemode",
    ],
)
async def test_user_rename_survives_a_reload(hass, xcc_setup, entity_id):
    entry, _, _ = await xcc_setup()
    registry = er.async_get(hass)
    registry.async_update_entity(entity_id, name="My name")
    await hass.async_block_till_done()

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    assert registry.async_get(entity_id).name == "My name"
    assert "My name" in hass.states.get(entity_id).attributes["friendly_name"]


async def test_names_written_by_older_versions_are_cleared(hass, xcc_setup):
    """Upgrade path: older versions stored the computed name of these platforms."""
    entry, _, _ = await xcc_setup()
    registry = er.async_get(hass)
    written = {
        e.entity_id: e.original_name
        for e in registry_entries(hass, entry, "sensor", "binary_sensor", "button")
        if e.entity_id
        not in ("binary_sensor.xcc_data_incomplete", "binary_sensor.xcc_system_fault")
    }
    assert None not in written.values()
    # Start over as an install made by 1.16: named entries, entry version 1.1.
    await hass.config_entries.async_unload(entry.entry_id)
    for entity_id, name in written.items():
        registry.async_update_entity(entity_id, name=name)
    registry.async_update_entity("select.xcc_fve_usemode", name="Mine")
    hass.config_entries.async_update_entry(entry, minor_version=1)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    kept = [
        f"{entity_id}: {registry.async_get(entity_id).name!r}"
        for entity_id in written
        if registry.async_get(entity_id).name is not None
    ]
    fail_if_any(kept, "stale names left in the registry")
    # Older versions never touched switch, number and select names.
    assert registry.async_get("select.xcc_fve_usemode").name == "Mine"
    assert entry.minor_version == 2


# --- F. Sensor state classes ------------------------------------------------


def _sensors(hass, entry, coordinator):
    """Yield ``(state, register NAME, descriptor data_type)`` of every sensor."""
    for e in registry_entries(hass, entry, "sensor"):
        live = coordinator.data["sensors"][xcc_id(e)]
        config = coordinator.get_entity_config(live["prop"])
        yield (
            hass.states.get(e.entity_id),
            live["attributes"].get("internal_name", ""),
            config.get("data_type"),
        )


async def test_numeric_sensors_have_a_state_class(hass, xcc_setup):
    """Without one, Home Assistant keeps no long-term statistics."""
    entry, coordinator, _ = await xcc_setup()
    missing = [
        f"{state.entity_id} = {state.state} ({register})"
        for state, register, data_type in _sensors(hass, entry, coordinator)
        if any(kind in register for kind in NUMERIC_REGISTERS)
        and data_type not in NON_NUMERIC_DATA_TYPES
        and state.attributes.get("state_class") is None
    ]
    fail_if_any(missing, "numeric sensors without a state_class")


async def test_battery_soc_is_a_measurement(hass, xcc_setup):
    await xcc_setup()
    state = hass.states.get("sensor.xcc_fvestats_menic_battery_soc")
    assert state.attributes.get("state_class") == "measurement"


async def test_text_sensors_have_no_state_class(hass, xcc_setup):
    """A state_class on text makes Home Assistant raise on every update."""
    entry, coordinator, _ = await xcc_setup()
    wrong = []
    for state, register, _ in _sensors(hass, entry, coordinator):
        if state.attributes.get("state_class") is None:
            continue
        try:
            float(state.state)
            numeric = True
        except ValueError:
            numeric = False
        if not numeric or any(kind in register for kind in NON_NUMERIC_REGISTERS):
            wrong.append(f"{state.entity_id} = {state.state} ({register})")
    fail_if_any(wrong, "non-numeric sensors with a state_class")
