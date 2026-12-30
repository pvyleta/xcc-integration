"""End to end: a page the controller did not answer at setup arrives later."""

from __future__ import annotations

import pytest

pytest.importorskip("homeassistant")
pytest.importorskip("pytest_homeassistant_custom_component")

from tests.ha_harness import (  # noqa: E402, F401
    FakeClient,
    fake_controller,
    registry_entries,
    xcc_setup,
)

pytestmark = pytest.mark.asyncio

LATE_PAGE = "TUV11.XML"


def _domains_on_page(hass, entry, coordinator, page: str) -> set[str]:
    return {
        e.domain
        for e in registry_entries(hass, entry)
        if (coordinator.entities.get(e.unique_id.split("_", 1)[1]) or {}).get("page") == page
    }


async def test_entities_of_a_late_page_appear_without_a_reload(
    hass, xcc_setup, monkeypatch
):
    down = {LATE_PAGE}
    real_fetch = FakeClient.fetch_page

    async def fetch_page(self, page):
        if page in down:
            raise Exception(f"Failed to fetch {page}: 500")
        return await real_fetch(self, page)

    monkeypatch.setattr(FakeClient, "fetch_page", fetch_page)

    entry, coordinator, _ = await xcc_setup()
    assert _domains_on_page(hass, entry, coordinator, LATE_PAGE) == set()
    before = len(registry_entries(hass, entry))

    down.clear()
    coordinator._last_update_time = 0  # the coordinator skips polls under 1 s apart
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert _domains_on_page(hass, entry, coordinator, LATE_PAGE) >= {
        "sensor", "number", "switch", "select",
    }
    assert len(registry_entries(hass, entry)) > before
    state = hass.states.get("number.xcc_tuvpozadovana")
    assert state is not None and state.state not in ("unavailable", "unknown")


async def test_a_later_poll_adds_nothing_twice(hass, xcc_setup):
    entry, coordinator, _ = await xcc_setup()
    before = {e.entity_id for e in registry_entries(hass, entry)}

    coordinator._last_update_time = 0
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert {e.entity_id for e in registry_entries(hass, entry)} == before


async def test_data_incomplete_stays_on_until_a_complete_poll(
    hass, xcc_setup, monkeypatch
):
    """Back from an outage with one page still missing is not a recovery."""
    entry, coordinator, _ = await xcc_setup()
    down: set[str] = set()
    outage = False
    real_fetch = FakeClient.fetch_page

    async def fetch_page(self, page):
        if outage or page in down:
            raise Exception(f"Failed to fetch {page}: 500")
        return await real_fetch(self, page)

    monkeypatch.setattr(FakeClient, "fetch_page", fetch_page)

    async def poll() -> str:
        coordinator._last_update_time = 0
        await coordinator.async_refresh()
        await hass.async_block_till_done()
        return hass.states.get("binary_sensor.xcc_data_incomplete").state

    outage = True
    for _ in range(coordinator.missing_page_alert_polls):
        state = await poll()
    assert state == "on"

    outage = False
    down.add(LATE_PAGE)
    assert await poll() == "on"

    down.clear()
    assert await poll() == "off"
