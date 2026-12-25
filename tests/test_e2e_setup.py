"""End to end: setup, polling interval, config and options flow, translations."""

from __future__ import annotations

import asyncio
from collections import Counter
from datetime import timedelta
from unittest.mock import patch

import pytest

pytest.importorskip("homeassistant")
pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.config_entries import SOURCE_USER, ConfigEntryState  # noqa: E402
from homeassistant.data_entry_flow import FlowResultType  # noqa: E402
from homeassistant.helpers.translation import async_get_translations  # noqa: E402
from pytest_homeassistant_custom_component.common import (  # noqa: E402
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.xcc import xcc_client  # noqa: E402
from custom_components.xcc.config_flow import XCCConfigFlow  # noqa: E402
from tests.ha_harness import (  # noqa: E402, F401
    ENTRY_DATA,
    IP,
    fail_if_any,
    fake_controller,
    registry_entries,
    running,
    xcc_setup,
)

pytestmark = pytest.mark.asyncio

USER_INPUT = {
    key: ENTRY_DATA[key]
    for key in ("ip_address", "username", "password", "scan_interval", "language")
}


# --- A. Setup ---------------------------------------------------------------


def _new_entry(hass) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain="xcc",
        unique_id=IP,
        version=XCCConfigFlow.VERSION,
        minor_version=XCCConfigFlow.MINOR_VERSION,
        data=ENTRY_DATA,
    )
    entry.add_to_hass(hass)
    return entry


async def test_cancelled_setup_stops_instead_of_retrying(hass, fake_controller):
    """Home Assistant cancels a setup that is still reading the controller."""
    reading = asyncio.Event()

    async def never_answers(self, page):
        reading.set()
        await asyncio.Event().wait()

    entry = _new_entry(hass)
    with patch.object(fake_controller, "fetch_page", never_answers):
        setup = asyncio.create_task(hass.config_entries.async_setup(entry.entry_id))
        await asyncio.wait_for(reading.wait(), 10)
        setup.cancel()
        with pytest.raises(asyncio.CancelledError):
            await setup

    assert entry.state is ConfigEntryState.SETUP_ERROR  # not SETUP_RETRY
    assert entry.entry_id not in hass.data["xcc"]


async def test_stray_cancellation_during_setup_is_retried(hass, fake_controller):
    """Older cores let a CancelledError nobody asked for through to the setup."""
    entry = _new_entry(hass)
    with patch(
        "custom_components.xcc.XCCDataUpdateCoordinator.async_config_entry_first_refresh",
        side_effect=asyncio.CancelledError,
    ):
        await hass.config_entries.async_setup(entry.entry_id)

    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert entry.entry_id not in hass.data["xcc"]
    await hass.config_entries.async_unload(entry.entry_id)


async def test_setup_creates_working_entities_on_every_platform(hass, xcc_setup):
    entry, _, _ = await xcc_setup()

    assert entry.state is ConfigEntryState.LOADED
    entries = registry_entries(hass, entry)
    assert set(Counter(e.domain for e in entries)) == {
        "sensor", "binary_sensor", "switch", "number", "select", "button", "time",
    }

    broken = []
    for e in entries:
        if e.disabled_by is not None:
            continue  # undocumented switches, see test_e2e_entity_registry.py
        state = hass.states.get(e.entity_id)
        # No state at all: Home Assistant rejected the entity while adding it.
        if state is None or state.state == "unavailable":
            broken.append(f"{e.entity_id}: {state and state.state}")
    fail_if_any(broken, "entities without a usable state after setup")


async def test_data_incomplete_sensor_is_off_after_a_complete_poll(hass, xcc_setup):
    await xcc_setup()
    assert hass.states.get("binary_sensor.xcc_data_incomplete").state == "off"


# --- B. Scan interval -------------------------------------------------------


async def test_scan_interval_comes_from_initial_setup(hass, xcc_setup):
    _, coordinator, _ = await xcc_setup(scan_interval=77)
    assert coordinator.update_interval == timedelta(seconds=77)


async def test_scan_interval_option_wins_over_initial_setup(hass, xcc_setup):
    _, coordinator, _ = await xcc_setup(options={"scan_interval": 45}, scan_interval=77)
    assert coordinator.update_interval == timedelta(seconds=45)


async def test_configure_changes_the_polling_rate(hass, xcc_setup, freezer):
    entry, old_coordinator, _ = await xcc_setup()

    form = await hass.config_entries.options.async_init(entry.entry_id)
    assert form["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        form["flow_id"], {"scan_interval": 30}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    _, coordinator, client = running(hass, entry)
    assert coordinator is not old_coordinator, "the entry was not reloaded"
    assert coordinator.update_interval == timedelta(seconds=30)

    # What the user sees: the controller is polled again after 30 s, not 120 s.
    client.requests.clear()
    freezer.tick(20)
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert client.requests == []
    freezer.tick(12)
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert "STAVJED1.XML" in [r.page for r in client.requests]


# --- G. Translations --------------------------------------------------------


async def test_english_texts_exist(hass, xcc_setup):
    await xcc_setup()
    empty = [
        category
        for category in ("config", "options", "issues")
        if not await async_get_translations(hass, "en", category, ["xcc"])
    ]
    assert empty == [], "no English texts; is translations/en.json missing?"


async def test_every_form_field_has_an_english_label(hass, xcc_setup):
    entry, _, _ = await xcc_setup()
    user = await hass.config_entries.flow.async_init(
        "xcc", context={"source": SOURCE_USER}
    )
    options = await hass.config_entries.options.async_init(entry.entry_id)

    missing = []
    for category, form in (("config", user), ("options", options)):
        texts = await async_get_translations(hass, "en", category, ["xcc"])
        for field in form["data_schema"].schema:
            key = f"component.xcc.{category}.step.{form['step_id']}.data.{field}"
            if not texts.get(key):
                missing.append(key)
    fail_if_any(missing, "form fields without an English label")


# --- H. Config flow ---------------------------------------------------------


async def _submit_user_step(hass, client_class):
    """Open the user form and submit it with ``client_class`` as the client."""
    with patch.object(xcc_client, "XCCClient", client_class):
        form = await hass.config_entries.flow.async_init(
            "xcc", context={"source": SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            form["flow_id"], USER_INPUT
        )
        await hass.async_block_till_done()
    return result


async def test_user_step_reports_wrong_credentials(hass, fake_controller):
    auth_error = getattr(xcc_client, "XCCAuthError", None)
    if auth_error is None:
        pytest.skip("xcc_client.XCCAuthError does not exist yet")

    class WrongPassword(fake_controller):
        connect_error = auth_error("Authentication failed")

    result = await _submit_user_step(hass, WrongPassword)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_user_step_reports_unreachable_controller(hass, fake_controller):
    class Unreachable(fake_controller):
        connect_error = Exception("Failed to get LOGIN.XML")

    result = await _submit_user_step(hass, Unreachable)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_user_step_creates_a_working_entry(hass, fake_controller):
    pages = await _submit_user_step(hass, fake_controller)
    assert (pages["type"], pages["step_id"]) == (FlowResultType.FORM, "pages")
    with patch.object(xcc_client, "XCCClient", fake_controller):
        result = await hass.config_entries.flow.async_configure(
            pages["flow_id"], {}  # the pages ticked by default
        )
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry.state is ConfigEntryState.LOADED
    assert entry.unique_id == IP
    assert USER_INPUT.items() <= entry.data.items()
    await hass.config_entries.async_unload(entry.entry_id)
