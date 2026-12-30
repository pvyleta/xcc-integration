"""End to end: an entity is available only while its value is being read."""

from __future__ import annotations

import re

import pytest

pytest.importorskip("homeassistant")
pytest.importorskip("pytest_homeassistant_custom_component")

from tests.ha_harness import (  # noqa: E402, F401
    LIVE_SAMPLE_DATA,
    FakeClient,
    fail_if_any,
    fake_controller,
    registry_entries,
    xcc_id,
    xcc_setup,
)

pytestmark = pytest.mark.asyncio

PAGE = "TUV11.XML"


@pytest.fixture(autouse=True)
def live_controller(fake_controller, monkeypatch):
    monkeypatch.setattr(fake_controller, "sample_dir", LIVE_SAMPLE_DATA)


async def _poll(hass, coordinator) -> None:
    coordinator._last_update_time = 0  # the coordinator skips polls under 1 s apart
    await coordinator.async_refresh()
    await hass.async_block_till_done()


def _states_by_page(hass, entry, coordinator) -> dict[str, list]:
    """States of the enabled entities, by the data page they are read from."""
    pages: dict[str, list] = {}
    for e in registry_entries(hass, entry):
        state = hass.states.get(e.entity_id)
        meta = coordinator.entities.get(xcc_id(e))
        if state is not None and meta is not None:
            pages.setdefault(meta["page"], []).append(state)
    return pages


async def test_every_entity_read_is_available(hass, xcc_setup):
    entry, coordinator, _ = await xcc_setup()
    states = _states_by_page(hass, entry, coordinator)
    assert len(states[PAGE]) > 20
    fail_if_any(
        [s.entity_id for page in states.values() for s in page if s.state == "unavailable"],
        "entities are unavailable although their page was read",
    )


async def test_entities_of_a_page_not_read_are_unavailable(
    hass, xcc_setup, monkeypatch
):
    down: set[str] = set()
    real_fetch = FakeClient.fetch_page

    async def fetch_page(self, page):
        if page in down:
            raise Exception(f"Failed to fetch {page}: 500")
        return await real_fetch(self, page)

    monkeypatch.setattr(FakeClient, "fetch_page", fetch_page)
    entry, coordinator, _ = await xcc_setup()
    domains = {s.domain for s in _states_by_page(hass, entry, coordinator)[PAGE]}
    assert domains >= {"sensor", "number", "switch", "select", "time"}

    down.add(PAGE)
    await _poll(hass, coordinator)

    states = _states_by_page(hass, entry, coordinator)
    fail_if_any(
        [f"{s.entity_id}={s.state}" for s in states[PAGE] if s.state != "unavailable"],
        "entities kept a state although their page was not read",
    )
    others = [s for page, group in states.items() if page != PAGE for s in group]
    assert others and not [s for s in others if s.state == "unavailable"]

    down.clear()
    await _poll(hass, coordinator)

    states = _states_by_page(hass, entry, coordinator)
    assert not [s for s in states[PAGE] if s.state == "unavailable"]


async def test_a_time_register_past_midnight_shows_what_it_holds(
    hass, xcc_setup, monkeypatch
):
    entry, coordinator, _ = await xcc_setup()
    time_entity = next(
        e for e in registry_entries(hass, entry, "time")
        if coordinator.entities[xcc_id(e)]["page"] == PAGE
    )
    register = coordinator.entities[xcc_id(time_entity)]["data"]["attributes"][
        "internal_name"
    ]
    assert "xcc_register_value" not in hass.states.get(time_entity.entity_id).attributes
    real_fetch = FakeClient.fetch_page

    async def fetch_page(self, page):
        xml = await real_fetch(self, page)
        return re.sub(
            rf'(NAME="{re.escape(register)}" VALUE=")[^"]*"', r'\g<1>24:00"', xml
        )

    monkeypatch.setattr(FakeClient, "fetch_page", fetch_page)
    await _poll(hass, coordinator)

    state = hass.states.get(time_entity.entity_id)
    # No clock shows 24:00, so there is no state; the value is not hidden.
    assert state.state == "unknown"
    assert state.attributes["xcc_register_value"] == "24:00"
