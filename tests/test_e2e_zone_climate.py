"""End to end: the thermostat of a room zone (climate platform).

The capture in sample_data/live comes from a controller with no zone in use,
so this controller is simulated: the menu names zones, the zone pages carry
values, and a POST changes what the next read returns.
"""

from __future__ import annotations

import importlib.util
import re
from unittest.mock import patch

import pytest

pytest.importorskip("homeassistant")
pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.xcc import climate, xcc_client
from tests.ha_harness import (  # noqa: F401
    IP,
    LIVE_SAMPLE_DATA,
    FakeClient,
    fake_controller,
    registry_entries,
    running,
    xcc_setup,
)

pytestmark = pytest.mark.asyncio

Z = "MULTIZONOVEOVLADANI-ZONA-"
S = "MULTIZONOVEOVLADANISTATS-ZONA-"

# Zone 0 heats only, zone 1 can cool, zone 2 is not run by room temperature.
ZONE_NAMES = {0: "Koupelna", 1: "", 2: "Dilna"}
ZONE_ICONS = {1: "3"}
ZONE_VALUES = {
    "MZONA10.XML": {
        f"{Z}POVOLENI": "1", f"{Z}POZADOVANA": "22.0",
        f"{S}TEPLOTA": "21.4", f"{S}OUTPUT": "100", "PAGENAME": "Koupelna",
    },
    "MZONA11.XML": {
        f"{Z}POVOLENI": "1", f"{Z}POZADOVANA": "24.5", f"{S}TEPLOTA": "26.1",
        f"{S}OUTPUT": "0", f"{Z}CONFIG-CHLAZENI": "1", f"{Z}REZIM": "1",
    },
    "MZONA12.XML": {f"{Z}CONFIG-RIZENI": "1", "PAGENAME": "Dilna"},
}


def _set_prop(xml: str, prop: str, value: str) -> str:
    out, count = re.subn(
        rf'(<INPUT P="{re.escape(prop)}" NAME="[^"]*" VALUE=")[^"]*"',
        rf'\g<1>{value}"',
        xml,
    )
    assert count == 1, prop
    return out


class ZoneController(FakeClient):
    """The live capture with three zones in use; it remembers what is written."""

    sample_dir = LIVE_SAMPLE_DATA
    written: dict[str, str] = {}  # register NAME -> value, shared across reloads

    async def fetch_page(self, page: str) -> str:
        xml = await super().fetch_page(page)
        if page == "main.xml":
            for zone, name in ZONE_NAMES.items():
                icon = ZONE_ICONS.get(zone, "0")
                xml, count = re.subn(
                    rf'(U="mzona\.xml\?p={zone}"[^>]*><INPUTN NAME="[^"]*" VALUE=")[^"]*'
                    r'("/><INPUTI NAME="[^"]*" VALUE=")[^"]*"',
                    rf'\g<1>{name}\g<2>{icon}"',
                    xml,
                )
                assert count == 1
        for prop, value in ZONE_VALUES.get(page, {}).items():
            xml = _set_prop(xml, prop, value)
        for register, value in self.written.items():
            xml = re.sub(
                rf'(NAME="{re.escape(register)}" VALUE=")[^"]*"', rf'\g<1>{value}"', xml
            )
        return xml

    async def write_register(self, page: str, register: str, value: str) -> bool:
        ok = await super().write_register(page, register, value)
        if ok:
            type(self).written[register] = value
        return ok


@pytest.fixture(autouse=True)
def zone_controller(fake_controller):
    ZoneController.written = {}
    with patch.object(xcc_client, "XCCClient", ZoneController):
        yield ZoneController


def _register(page: str, prop: str) -> str:
    xml = (LIVE_SAMPLE_DATA / page).read_text(encoding="windows-1250")
    return re.search(rf'<INPUT P="{re.escape(prop)}" NAME="([^"]+)"', xml).group(1)


async def _call(hass, client, service: str, entity_id: str, **data):
    client.requests.clear()
    await hass.services.async_call(
        "climate", service, {"entity_id": entity_id, **data}, blocking=True
    )
    # The refresh a write asks for is debounced; read the controller now.
    coordinator = hass.data["xcc"][hass.config_entries.async_entries("xcc")[0].entry_id]
    coordinator._last_update_time = 0  # the coordinator skips polls under 1 s apart
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    return [(r.page, r.data) for r in client.posts]


async def test_each_room_temperature_zone_gets_a_thermostat(hass, xcc_setup):
    entry, coordinator, client = await xcc_setup()

    climates = {e.entity_id for e in registry_entries(hass, entry, "climate")}
    # Zone 2 is controlled by something else: its page has no room temperature.
    assert climates == {"climate.xcc_mzona0", "climate.xcc_mzona1"}

    bathroom = hass.states.get("climate.xcc_mzona0")
    assert bathroom.state == "heat"
    assert bathroom.attributes["current_temperature"] == 21.4
    assert bathroom.attributes["temperature"] == 22.0
    assert bathroom.attributes["hvac_action"] == "heating"
    assert bathroom.attributes["hvac_modes"] == ["off", "heat"]
    assert bathroom.attributes["valve_opening"] == 100
    assert bathroom.attributes["friendly_name"] == "Room Zones Koupelna"

    second = hass.states.get("climate.xcc_mzona1")
    assert second.state == "cool"
    assert second.attributes["hvac_action"] == "idle"
    assert second.attributes["hvac_modes"] == ["off", "heat", "cool", "auto"]
    assert second.attributes["friendly_name"] == "Room Zones Zone 2"

    # On the zones' device, next to the entities it is built from.
    registry = er.async_get(hass)
    device = registry.async_get("climate.xcc_mzona0").device_id
    assert device == registry.async_get("number.xcc_mzona0_pozadovana").device_id
    assert dr.async_get(hass).async_get(device).name == "Room Zones"


async def test_set_temperature_writes_the_zones_own_register(hass, xcc_setup):
    entry, coordinator, client = await xcc_setup()

    posts = await _call(
        hass, client, "set_temperature", "climate.xcc_mzona0", temperature=20.3
    )

    register = _register("MZONA10.XML", f"{Z}POZADOVANA")
    assert posts == [(f"http://{IP}/MZONA10.XML", {register: "20.3"})]
    # The next poll reads the new value back.
    assert hass.states.get("climate.xcc_mzona0").attributes["temperature"] == 20.3
    assert hass.states.get("number.xcc_mzona0_pozadovana").state == "20.3"

    posts = await _call(
        hass, client, "set_temperature", "climate.xcc_mzona1", temperature=25
    )
    register = _register("MZONA11.XML", f"{Z}POZADOVANA")
    assert posts == [(f"http://{IP}/MZONA11.XML", {register: "25.0"})]


async def test_off_and_on_write_the_zone_switch(hass, xcc_setup):
    entry, coordinator, client = await xcc_setup()
    switch = _register("MZONA10.XML", f"{Z}POVOLENI")
    url = f"http://{IP}/MZONA10.XML"

    posts = await _call(hass, client, "set_hvac_mode", "climate.xcc_mzona0", hvac_mode="off")
    assert posts == [(url, {switch: "0"})]
    state = hass.states.get("climate.xcc_mzona0")
    assert (state.state, state.attributes["hvac_action"]) == ("off", "off")
    assert hass.states.get("switch.xcc_mzona0_povoleni").state == "off"

    posts = await _call(hass, client, "set_hvac_mode", "climate.xcc_mzona0", hvac_mode="heat")
    assert posts == [(url, {switch: "1"})]
    assert hass.states.get("climate.xcc_mzona0").state == "heat"

    assert await _call(hass, client, "turn_off", "climate.xcc_mzona0") == [(url, {switch: "0"})]
    assert await _call(hass, client, "turn_on", "climate.xcc_mzona0") == [(url, {switch: "1"})]


async def test_commands_do_not_depend_on_the_last_poll(hass, xcc_setup):
    """Off then heat before any poll: the stale "on" must not swallow the second."""
    entry, coordinator, client = await xcc_setup()
    switch = _register("MZONA10.XML", f"{Z}POVOLENI")
    url = f"http://{IP}/MZONA10.XML"
    client.requests.clear()
    for mode in ("off", "heat"):
        await hass.services.async_call(
            "climate", "set_hvac_mode",
            {"entity_id": "climate.xcc_mzona0", "hvac_mode": mode}, blocking=True,
        )
    assert [(r.page, r.data) for r in client.posts] == [
        (url, {switch: "0"}), (url, {switch: "1"}),
    ]

    # The same for the mode of a zone that can cool: auto, then back to cool.
    url = f"http://{IP}/MZONA11.XML"
    mode_register = _register("MZONA11.XML", f"{Z}REZIM")
    client.requests.clear()
    for mode in ("auto", "cool"):
        await hass.services.async_call(
            "climate", "set_hvac_mode",
            {"entity_id": "climate.xcc_mzona1", "hvac_mode": mode}, blocking=True,
        )
    assert [r.data for r in client.posts if mode_register in r.data] == [
        {mode_register: "2"}, {mode_register: "1"},
    ]


async def test_mode_of_a_zone_that_can_cool(hass, xcc_setup):
    entry, coordinator, client = await xcc_setup()
    url = f"http://{IP}/MZONA11.XML"
    mode = _register("MZONA11.XML", f"{Z}REZIM")
    switch = _register("MZONA11.XML", f"{Z}POVOLENI")

    posts = await _call(hass, client, "set_hvac_mode", "climate.xcc_mzona1", hvac_mode="auto")
    assert posts == [(url, {mode: "2"}), (url, {switch: "1"})]
    assert hass.states.get("climate.xcc_mzona1").state == "auto"

    await _call(hass, client, "set_hvac_mode", "climate.xcc_mzona1", hvac_mode="off")
    # From off: the mode first, then the switch.
    posts = await _call(hass, client, "set_hvac_mode", "climate.xcc_mzona1", hvac_mode="heat")
    assert posts == [(url, {mode: "0"}), (url, {switch: "1"})]
    assert hass.states.get("climate.xcc_mzona1").state == "heat"


async def test_a_mode_the_zone_does_not_have_is_refused(hass, xcc_setup):
    entry, coordinator, client = await xcc_setup()
    with pytest.raises(Exception) as raised:
        await _call(hass, client, "set_hvac_mode", "climate.xcc_mzona0", hvac_mode="cool")
    assert not isinstance(raised.value, AssertionError)
    assert client.posts == []


async def test_a_refused_write_is_an_error(hass, xcc_setup):
    entry, coordinator, client = await xcc_setup()
    client.post_status = 500
    with pytest.raises(HomeAssistantError):
        await _call(
            hass, client, "set_temperature", "climate.xcc_mzona0", temperature=19
        )
    assert hass.states.get("climate.xcc_mzona0").attributes["temperature"] == 22.0


async def test_cleanup_keeps_thermostats_of_zones_still_read(hass, xcc_setup):
    entry, coordinator, client = await xcc_setup()
    registry = er.async_get(hass)
    stale = registry.async_get_or_create(
        "climate", "xcc", f"{IP}_xcc_mzona7", config_entry=entry,
        suggested_object_id="xcc_mzona7",
    )

    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "clean_up_entities": True}
    )
    await hass.async_block_till_done()

    assert "clean_up_entities" not in entry.options
    assert registry.async_get(stale.entity_id) is None
    assert registry.async_get("climate.xcc_mzona0") is not None
    assert hass.states.get("climate.xcc_mzona0").state == "heat"


async def test_no_zone_in_use_means_no_thermostat(hass, xcc_setup, fake_controller, monkeypatch):
    monkeypatch.setattr(fake_controller, "sample_dir", LIVE_SAMPLE_DATA)
    with patch.object(xcc_client, "XCCClient", fake_controller):
        entry, coordinator, client = await xcc_setup()
    assert registry_entries(hass, entry, "climate") == []


async def test_zone_no_longer_run_by_room_temperature(hass, xcc_setup, monkeypatch):
    entry, coordinator, client = await xcc_setup()
    monkeypatch.setitem(ZONE_VALUES["MZONA10.XML"], f"{Z}CONFIG-RIZENI", "1")
    coordinator._last_update_time = 0
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    # The controller would not use a setpoint written now.
    assert hass.states.get("climate.xcc_mzona0").state == "unavailable"
    assert hass.states.get("climate.xcc_mzona1").state == "cool"

    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "clean_up_entities": True}
    )
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    assert registry.async_get("climate.xcc_mzona0") is None
    assert registry.async_get("climate.xcc_mzona1") is not None


async def test_unread_mode_of_a_cooling_zone_is_unknown(hass, xcc_setup, monkeypatch):
    """The controller sends the mode empty: not Heat, and Heat is not faked."""
    monkeypatch.setitem(ZONE_VALUES["MZONA11.XML"], f"{Z}REZIM", "")
    entry, coordinator, client = await xcc_setup()

    state = hass.states.get("climate.xcc_mzona1")
    assert state.state == "unknown"
    assert state.attributes["hvac_modes"] == ["off", "heat", "cool", "auto"]

    client.requests.clear()
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "climate", "set_hvac_mode",
            {"entity_id": "climate.xcc_mzona1", "hvac_mode": "heat"}, blocking=True,
        )
    # Not even the switch: the zone would start in whatever mode it holds.
    assert client.posts == []


async def test_temperatures_have_old_and_new_names(hass, xcc_setup, caplog):
    """Home Assistant 2026.12 renamed them; older versions know only the old names."""
    await xcc_setup()
    entity = hass.data["climate"].get_entity("climate.xcc_mzona0")
    assert entity._attr_temperature_unit == entity._attr_native_temperature_unit == "°C"
    assert entity.current_temperature == entity.native_current_temperature == 21.4
    assert entity.target_temperature == entity.native_target_temperature == 22.0

    # The deprecation is reported while the class is defined: define it again.
    caplog.clear()
    spec = importlib.util.spec_from_file_location(
        "custom_components.xcc.climate_again", climate.__file__
    )
    spec.loader.exec_module(importlib.util.module_from_spec(spec))
    assert "deprecated" not in caplog.text
