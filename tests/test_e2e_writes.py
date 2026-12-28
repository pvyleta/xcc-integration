"""End to end: what a service call on an entity sends to the controller."""

from __future__ import annotations

import pytest

pytest.importorskip("homeassistant")
pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.exceptions import HomeAssistantError  # noqa: E402

from custom_components.xcc.entity_helpers import register_scale  # noqa: E402
from homeassistant.helpers import entity_registry as er  # noqa: E402

from tests.ha_harness import (  # noqa: E402, F401
    IP,
    fail_if_any,
    fake_controller,
    registry_entries,
    running,
    xcc_id,
    xcc_setup,
)

pytestmark = pytest.mark.asyncio

# Every button of the sample pages and the ``value`` of the <button> element it
# is named after. MAIN-...-SANITACE has two (Stop=0, Run=1); the entity is "Run".
BUTTON_VALUES = {
    "xcc_flash_state": "3",
    "xcc_main_priorizatorspotreby_prituv_sanitace": "1",
    # The second button on the same register: Stop.
    "xcc_main_priorizatorspotreby_prituv_sanitace_0": "0",
}


async def _call(hass, client, service: str, entity_id: str, **data):
    """Call ``domain.service``; return ``(requests sent, error or None)``."""
    client.requests.clear()
    error = None
    try:
        await hass.services.async_call(
            entity_id.split(".")[0], service, {"entity_id": entity_id, **data}, blocking=True
        )
    except Exception as err:  # noqa: BLE001 - reported together with the others
        error = err
    return list(client.requests), error


def _write_problem(requests, error, live, value: str | None = None) -> str | None:
    """What is wrong with the write of one entity, or None.

    ``live`` is the entity's record in ``coordinator.data``: the page it was
    read from and the register NAME found there.
    """
    if error is not None:
        return f"raised {error!r}"
    posts = [r for r in requests if r.method == "POST"]
    if len(posts) != 1:
        return f"{len(posts)} POSTs instead of 1"
    post = posts[0]
    url = f"http://{IP}/{live['page']}"
    if post.page != url:
        return f"POST to {post.page} instead of {url}"
    register = live["attributes"]["internal_name"]
    if not register or list(post.data) != [register]:
        return f"wrote register {list(post.data)} instead of {register!r}"
    # The refresh after the write may fetch pages; a lookup comes before it.
    lookups = [r.page for r in requests[: requests.index(post)]]
    if lookups:
        return f"fetched {lookups} before writing"
    if value is not None and post.data[register] != value:
        return f"sent {post.data[register]!r} instead of {value!r}"
    return None


# --- C. Writes --------------------------------------------------------------


async def test_every_switch_writes_its_own_register(hass, xcc_setup):
    entry, coordinator, client = await xcc_setup()
    problems = []
    registry = er.async_get(hass)
    # Undocumented switches are created disabled; this test wants all of them.
    for e in registry_entries(hass, entry, "switch"):
        if e.disabled_by is not None:
            registry.async_update_entity(e.entity_id, disabled_by=None)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    entry, coordinator, client = running(hass, entry)

    for e in registry_entries(hass, entry, "switch"):
        live = coordinator.data["switches"][xcc_id(e)]
        for service, value in (("turn_on", "1"), ("turn_off", "0")):
            requests, error = await _call(hass, client, service, e.entity_id)
            problem = _write_problem(requests, error, live, value)
            if problem:
                problems.append(f"{e.entity_id} {service}: {problem}")
    fail_if_any(problems, "switch writes went wrong")


async def test_every_number_writes_its_own_register(hass, xcc_setup):
    entry, coordinator, client = await xcc_setup()
    problems = []
    for e in registry_entries(hass, entry, "number"):
        live = coordinator.data["numbers"][xcc_id(e)]
        state = hass.states.get(e.entity_id)
        low, high = state.attributes["min"], state.attributes["max"]
        value = min(max(float(state.state), low), high)
        requests, error = await _call(hass, client, "set_value", e.entity_id, value=value)
        problem = _write_problem(requests, error, live)
        if problem is None:
            sent = next(r for r in requests if r.method == "POST").data
            # A kW field over a W register sends W (descriptor ``multi``).
            want = value * register_scale(coordinator.get_entity_config(live["prop"]))
            if [float(v) for v in sent.values()] != [want]:
                problem = f"sent {sent} instead of {want}"
        if problem:
            problems.append(f"{e.entity_id}: {problem}")
    fail_if_any(problems, "number writes went wrong")


async def test_a_number_that_is_not_finite_is_never_sent(hass, xcc_setup):
    """Home Assistant's own min/max check lets NaN through."""
    entry, _, client = await xcc_setup()
    problems = []
    for e in registry_entries(hass, entry, "number"):
        requests, error = await _call(
            hass, client, "set_value", e.entity_id, value=float("nan")
        )
        sent = [r.data for r in requests if r.method == "POST"]
        if sent or not isinstance(error, HomeAssistantError):
            problems.append(f"{e.entity_id}: sent {sent}, raised {error!r}")
    fail_if_any(problems, "NaN was not refused")


async def test_every_select_writes_the_option_value_to_its_own_register(hass, xcc_setup):
    entry, coordinator, client = await xcc_setup()
    problems = []
    for e in registry_entries(hass, entry, "select"):
        live = coordinator.data["selects"][xcc_id(e)]
        labels = hass.states.get(e.entity_id).attributes["options"]
        # Options keep the descriptor's order, so the last label has its last value.
        value = coordinator.get_entity_config(live["prop"])["options"][-1]["value"]
        requests, error = await _call(
            hass, client, "select_option", e.entity_id, option=labels[-1]
        )
        problem = _write_problem(requests, error, live, value)
        if problem:
            problems.append(f"{e.entity_id}: {problem}")
    fail_if_any(problems, "select writes went wrong")


async def test_select_sends_the_controller_value_not_the_label(hass, xcc_setup):
    """The same as above with literal values, independent of the parser."""
    _, _, client = await xcc_setup()
    requests, error = await _call(
        hass, client, "select_option", "select.xcc_fve_usemode", option="Backup"
    )
    assert error is None
    posts = [r for r in requests if r.method == "POST"]
    assert [list(p.data.values()) for p in posts] == [["5"]]


@pytest.mark.parametrize(
    ("domain", "service"),
    [
        ("switch", "turn_on"),
        ("number", "set_value"),
        ("select", "select_option"),
        ("button", "press"),
    ],
)
async def test_refused_write_is_reported_to_the_user(hass, xcc_setup, domain, service):
    entry, _, client = await xcc_setup()
    client.post_status = 500
    entity_id = registry_entries(hass, entry, domain)[0].entity_id
    attributes = hass.states.get(entity_id).attributes
    data = {
        "number": lambda: {"value": attributes["min"]},
        "select": lambda: {"option": attributes["options"][0]},
    }.get(domain, dict)()

    requests, error = await _call(hass, client, service, entity_id, **data)

    assert isinstance(error, HomeAssistantError)
    assert [r.method for r in requests].count("POST") == 1, "the write was never sent"


# --- D. Buttons -------------------------------------------------------------


async def test_backup_buttons_sharing_one_prop_are_not_exposed(hass, xcc_setup):
    """Save, load and delete of three backups are one prop: pressing is a gamble."""
    entry, coordinator, _ = await xcc_setup()
    assert "xcc_flash_readwrite" not in coordinator.data["buttons"]
    # By unique_id: the entity_id could be spelled differently.
    assert "xcc_flash_readwrite" not in {
        xcc_id(e) for e in registry_entries(hass, entry, "button")
    }


async def test_button_press_sends_its_descriptor_value(hass, xcc_setup):
    entry, coordinator, client = await xcc_setup()
    buttons = {xcc_id(e): e.entity_id for e in registry_entries(hass, entry, "button")}
    assert buttons.keys() >= BUTTON_VALUES.keys()

    problems = []
    for key, value in BUTTON_VALUES.items():
        requests, error = await _call(hass, client, "press", buttons[key])
        problem = _write_problem(requests, error, coordinator.data["buttons"][key], value)
        if problem:
            problems.append(f"{buttons[key]}: {problem}")
    fail_if_any(problems, "button presses went wrong")


async def test_no_button_without_a_known_value(hass, xcc_setup):
    """A new button must be added to BUTTON_VALUES, after checking what it does."""
    entry, _, _ = await xcc_setup()
    found = {xcc_id(e) for e in registry_entries(hass, entry, "button")}
    assert found == BUTTON_VALUES.keys()
