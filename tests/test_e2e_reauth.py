"""End to end: a refused password asks for a new one instead of retrying forever."""

from __future__ import annotations

from unittest.mock import patch

import pytest

pytest.importorskip("homeassistant")
pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState  # noqa: E402
from homeassistant.data_entry_flow import FlowResultType  # noqa: E402
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

from custom_components.xcc import xcc_client  # noqa: E402
from custom_components.xcc.config_flow import XCCConfigFlow  # noqa: E402
from tests.ha_harness import (  # noqa: E402, F401
    ENTRY_DATA,
    IP,
    fake_controller,
    xcc_setup,
)

pytestmark = pytest.mark.asyncio


def _reauth_flows(hass):
    return [
        flow
        for flow in hass.config_entries.flow.async_progress_by_handler("xcc")
        if flow["context"]["source"] == SOURCE_REAUTH
    ]


async def test_refused_password_at_setup_asks_for_a_new_one(hass, fake_controller):
    class WrongPassword(fake_controller):
        connect_error = xcc_client.XCCAuthError("Authentication failed")

    entry = MockConfigEntry(
        domain="xcc",
        unique_id=IP,
        version=XCCConfigFlow.VERSION,
        minor_version=XCCConfigFlow.MINOR_VERSION,
        data={**ENTRY_DATA, "password": "changed-on-the-controller"},
    )
    entry.add_to_hass(hass)

    with patch.object(xcc_client, "XCCClient", WrongPassword):
        assert not await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.state is ConfigEntryState.SETUP_ERROR

        (flow,) = _reauth_flows(hass)
        assert flow["step_id"] == "reauth_confirm"

        again = await hass.config_entries.flow.async_configure(
            flow["flow_id"], {"username": "xcc", "password": "still wrong"}
        )
        assert again["type"] is FlowResultType.FORM
        assert again["errors"] == {"base": "invalid_auth"}

    done = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"username": "xcc", "password": "right"}
    )
    await hass.async_block_till_done()

    assert done["type"] is FlowResultType.ABORT
    assert done["reason"] == "reauth_successful"
    assert entry.data["password"] == "right"
    assert entry.data["ip_address"] == IP
    assert entry.state is ConfigEntryState.LOADED
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_refused_password_during_a_poll_asks_for_a_new_one(hass, xcc_setup):
    entry, coordinator, client = await xcc_setup()
    assert not _reauth_flows(hass)

    async def refused(page):
        raise xcc_client.XCCAuthError("Authentication failed")

    client.fetch_page = refused
    coordinator._last_update_time = 0
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    (flow,) = _reauth_flows(hass)
    assert flow["context"]["entry_id"] == entry.entry_id


async def test_reauth_form_has_texts(hass, xcc_setup):
    from homeassistant.helpers.translation import async_get_translations

    await xcc_setup()
    for language in ("en", "cs"):
        texts = await async_get_translations(hass, language, "config", ["xcc"])
        for key in (
            "step.reauth_confirm.title",
            "step.reauth_confirm.data.username",
            "step.reauth_confirm.data.password",
            "abort.reauth_successful",
        ):
            assert texts.get(f"component.xcc.config.{key}"), (language, key)
