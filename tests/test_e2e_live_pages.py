"""End to end on the capture of one controller with every page (sample_data/live).

Page discovery from the menu, block visibility, the page choice, the cleanup
of entities no longer read, schedules, the heating curve, per-value buttons.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

pytest.importorskip("homeassistant")
pytest.importorskip("pytest_homeassistant_custom_component")

from homeassistant.config_entries import SOURCE_USER, ConfigEntryState  # noqa: E402
from homeassistant.data_entry_flow import FlowResultType  # noqa: E402
from homeassistant.helpers import entity_registry as er  # noqa: E402
from pytest_homeassistant_custom_component.common import (  # noqa: E402
    MockConfigEntry,
)

from custom_components.xcc import xcc_client  # noqa: E402
from custom_components.xcc.descriptor_parser import XCCDescriptorParser  # noqa: E402
from tests.ha_harness import (  # noqa: E402, F401
    ENTRY_DATA,
    IP,
    LIVE_SAMPLE_DATA,
    FakeClient,
    Request,
    fake_controller,
    registry_entries,
    running,
    xcc_id,
    xcc_setup,
)
from tests.sample_io import read_sample_xml  # noqa: E402

pytestmark = pytest.mark.asyncio

# What this controller shows in its own web interface on the day of capture.
PAGES_READ = {
    "STAVJED1.XML", "STATUS.XML", "NAST1.XML", "NAST2.XML", "NAST3.XML",
    "OKRUH10.XML", "OKRUH20.XML", "OKRUH12.XML",
    "TUV11.XML", "TUV13.XML", "BIV1.XML",
    "FVE4.XML", "FVE6.XML", "FVEINV10.XML", "FVESOC1.XML",
    "POCASI1.XML", "DIAG1.XML",
}

# Entity ids automations of one installation rely on. 2.1 must keep them.
ENTITY_IDS_IN_USE = """
binary_sensor.xcc_blokyspotreby3_ok binary_sensor.xcc_blokyspotreby_ok
binary_sensor.xcc_data_incomplete binary_sensor.xcc_okruh2_blokyspotreby_ok
binary_sensor.xcc_schlazeni binary_sensor.xcc_sobeh0run binary_sensor.xcc_steptuv
number.xcc_fve_chrgconfig_manualcurrent number.xcc_okruh2_konstanta
number.xcc_okruh2_pozadovana number.xcc_to_adaptace_hysterezeh
number.xcc_to_konstanta number.xcc_to_pozadovana number.xcc_tuvminimalni
number.xcc_tuvpozadovana number.xcc_tuvtopitexterneod
select.xcc_fve_socconfig_socmode select.xcc_okruh2_konstantni
select.xcc_okruh2_rezimprostor select.xcc_to_rezimprostor select.xcc_tuvtopitexterne
sensor.xcc_blokyspotreby_set sensor.xcc_fvestats_demandchrgcurr
sensor.xcc_fvestats_menic_battery_soc sensor.xcc_fvestats_odlozenenabijeni
sensor.xcc_okruh2_blokyspotreby_set sensor.xcc_okruh2_natop_stat_run
sensor.xcc_pagename sensor.xcc_sakttep sensor.xcc_schyba sensor.xcc_spoztep
sensor.xcc_svenku sensor.xcc_tcstav0_prikon sensor.xcc_tcstav0_td
sensor.xcc_tcstav0_tlaksani sensor.xcc_tcstav0_vykon sensor.xcc_to_vstupnit
sensor.xcc_to_vystupnit sensor.xcc_ttuv sensor.xcc_tuvexternivystup
switch.xcc_fve_config_meniceconfig_komunikovat
switch.xcc_fve_config_meniceconfig_readonly switch.xcc_fve_enabled
switch.xcc_fve_inverter0_writingbatchrgcurr switch.xcc_okruh2_config_chlazeni
switch.xcc_okruh2_povoleni switch.xcc_to_config_chlazeni switch.xcc_to_povoleni
""".split()


@pytest.fixture(autouse=True)
def live_controller(fake_controller, monkeypatch):
    monkeypatch.setattr(fake_controller, "sample_dir", LIVE_SAMPLE_DATA)


def _data_pages(client) -> set[str]:
    return {
        r.page for r in client.requests
        if r.method == "GET" and r.page.endswith(".XML")
    }


def _ids(hass, entry) -> set[str]:
    return {e.entity_id for e in registry_entries(hass, entry)}


async def _press_or_set(hass, client, service: str, entity_id: str, **data):
    client.requests.clear()
    await hass.services.async_call(
        entity_id.split(".")[0], service, {"entity_id": entity_id, **data}, blocking=True
    )
    return [(r.page.rsplit("/", 1)[-1], r.data) for r in client.posts]


# --- Which pages are read -----------------------------------------------------
async def test_reads_the_pages_the_controller_shows(hass, xcc_setup):
    entry, coordinator, client = await xcc_setup()
    # FVE3.XML: read once, to learn a value one of its blocks hangs on.
    assert _data_pages(client) == PAGES_READ | {"FVE3.XML"}
    assert {m["page"] for m in coordinator.entities.values()} == PAGES_READ - {"DIAG1.XML"}
    assert coordinator.last_missing_pages == []
    client.requests.clear()
    coordinator._last_update_time = 0
    await coordinator.async_refresh()
    assert _data_pages(client) == PAGES_READ
    # No page is asked for twice in a poll.
    gets = [r.page for r in client.requests if r.page.endswith(".XML")]
    assert len(gets) == len(set(gets))


async def test_entity_ids_in_use_survive(hass, xcc_setup):
    entry, _, _ = await xcc_setup()
    missing = sorted(set(ENTITY_IDS_IN_USE) - _ids(hass, entry))
    assert not missing


async def test_no_entity_is_unavailable(hass, xcc_setup):
    entry, _, _ = await xcc_setup()
    broken = [
        e.entity_id for e in registry_entries(hass, entry)
        if e.disabled_by is None
        and e.entity_id != "binary_sensor.xcc_system_fault"
        and (hass.states.get(e.entity_id) is None
             or hass.states.get(e.entity_id).state == "unavailable")
    ]
    assert not broken[:10], len(broken)


async def test_a_block_that_becomes_visible_brings_its_page(
    hass, xcc_setup, monkeypatch
):
    """FVE1.XML is behind FVE-ENABLED = 1, which this controller has at 0."""
    entry, coordinator, client = await xcc_setup()
    assert "FVE1.XML" not in _data_pages(client)
    before = _ids(hass, entry)

    real_fetch = FakeClient.fetch_page

    async def fetch_page(self, page):
        text = await real_fetch(self, page)
        if 'P="FVE-ENABLED"' in text:  # every PV page carries it
            head, sep, tail = text.partition('P="FVE-ENABLED"')
            text = head + sep + tail.replace('VALUE="0"', 'VALUE="1"', 1)
        return text

    monkeypatch.setattr(FakeClient, "fetch_page", fetch_page)
    client.requests.clear()
    coordinator._last_update_time = 0
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    assert "FVE1.XML" in _data_pages(client)
    assert len(_ids(hass, entry) - before) > 50


# --- The page choice ----------------------------------------------------------
async def test_unticked_page_is_not_read(hass, xcc_setup):
    entry, _, client = await xcc_setup(options={"disabled_pages": ["fve.xml"]})
    entry, coordinator, client = running(hass, entry)
    assert not {"FVE4.XML", "FVE6.XML"} & _data_pages(client)
    assert not [m for m in coordinator.entities.values() if m["page"] in ("FVE4.XML", "FVE6.XML")]
    assert "number.xcc_tuvpozadovana" in _ids(hass, entry)


async def test_ticked_unused_page_is_read(hass, xcc_setup):
    entry, _, client = await xcc_setup(options={"enabled_pages": ["tuv2.xml"]})
    assert "TUV21.XML" in _data_pages(client)
    assert "binary_sensor.xcc_blokyspotreby6_ok" in _ids(hass, entry)


async def test_configure_offers_the_menu_and_removes_unticked_entities(hass, xcc_setup):
    entry, coordinator, _ = await xcc_setup()
    weather = {
        e.entity_id for e in registry_entries(hass, entry)
        if (coordinator.entities.get(xcc_id(e)) or {}).get("page") == "POCASI1.XML"
    }
    assert len(weather) > 10

    form = await hass.config_entries.options.async_init(entry.entry_id)
    field = next(k for k in form["data_schema"].schema if k == "pages")
    ticked = field.default()
    assert set(ticked) == {
        "okruh.xml?page=0", "okruh.xml?page=2", "tuv1.xml", "biv.xml", "fve.xml",
        "pocasi.xml", "nast.xml", "fveinv.xml?page=0", "fvesoc.xml",
    }
    result = await hass.config_entries.options.async_configure(
        form["flow_id"],
        {"scan_interval": 120, "language": "english",
         "pages": [p for p in ticked if p != "pocasi.xml"]},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert entry.options["disabled_pages"] == ["pocasi.xml"]
    assert "clean_up_entities" not in entry.options  # one-shot
    left = _ids(hass, entry)
    assert not weather & left
    assert set(ENTITY_IDS_IN_USE) <= left
    assert "POCASI1.XML" not in _data_pages(running(hass, entry).client)


async def test_configure_without_a_page_change_removes_nothing(hass, xcc_setup):
    entry, _, _ = await xcc_setup()
    before = _ids(hass, entry)
    form = await hass.config_entries.options.async_init(entry.entry_id)
    ticked = next(k for k in form["data_schema"].schema if k == "pages").default()
    await hass.config_entries.options.async_configure(
        form["flow_id"], {"scan_interval": 60, "language": "english", "pages": ticked}
    )
    await hass.async_block_till_done()
    assert entry.options.get("enabled_pages") == []
    assert entry.options.get("disabled_pages") == []
    assert _ids(hass, entry) == before


async def test_setup_flow_asks_for_pages(hass, fake_controller):
    user_input = {
        k: ENTRY_DATA[k]
        for k in ("ip_address", "username", "password", "scan_interval", "language")
    }
    with patch.object(xcc_client, "XCCClient", fake_controller):
        form = await hass.config_entries.flow.async_init(
            "xcc", context={"source": SOURCE_USER}
        )
        pages_form = await hass.config_entries.flow.async_configure(
            form["flow_id"], user_input
        )
        assert pages_form["type"] is FlowResultType.FORM
        assert pages_form["step_id"] == "pages"
        field = next(k for k in pages_form["data_schema"].schema if k == "pages")
        ticked = field.default()
        assert "tuv1.xml" in ticked and "tuv2.xml" not in ticked
        result = await hass.config_entries.flow.async_configure(
            pages_form["flow_id"], {"pages": [*ticked, "tuv2.xml"]}
        )
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry.options == {"enabled_pages": ["tuv2.xml"], "disabled_pages": []}
    assert entry.state is ConfigEntryState.LOADED
    assert "binary_sensor.xcc_blokyspotreby6_ok" in _ids(hass, entry)
    await hass.config_entries.async_unload(entry.entry_id)


# --- Upgrade from 2.0 ---------------------------------------------------------
async def test_upgrade_removes_entities_no_longer_read_once(hass, fake_controller):
    entry = MockConfigEntry(
        domain="xcc", unique_id=IP, version=1, minor_version=3, data=dict(ENTRY_DATA)
    )
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    # A pool page 2.0 read, and a schedule time 2.0 had as a text sensor.
    gone = registry.async_get_or_create(
        "sensor", "xcc", f"{IP}_xcc_bazen_teplota", config_entry=entry,
        suggested_object_id="xcc_bazen_teplota",
    )
    moved = registry.async_get_or_create(
        "sensor", "xcc", f"{IP}_xcc_us_mon_ton1", config_entry=entry,
        suggested_object_id="xcc_us_mon_ton1",
    )
    kept = registry.async_get_or_create(
        "sensor", "xcc", f"{IP}_xcc_svenku", config_entry=entry,
        suggested_object_id="xcc_svenku",
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.minor_version == 4
    ids = _ids(hass, entry)
    assert gone.entity_id not in ids and moved.entity_id not in ids
    assert kept.entity_id in ids
    assert "time.xcc_us_mon_ton1" in ids
    assert "binary_sensor.xcc_data_incomplete" in ids
    assert "binary_sensor.xcc_system_fault" in ids
    await hass.config_entries.async_unload(entry.entry_id)


async def test_upgrade_keeps_entities_when_the_first_poll_is_incomplete(
    hass, fake_controller, monkeypatch
):
    real_fetch = FakeClient.fetch_page

    async def fetch_page(self, page):
        if page == "TUV11.XML":
            raise Exception("Failed to fetch TUV11.XML: 500")
        return await real_fetch(self, page)

    monkeypatch.setattr(FakeClient, "fetch_page", fetch_page)
    entry = MockConfigEntry(
        domain="xcc", unique_id=IP, version=1, minor_version=3, data=dict(ENTRY_DATA)
    )
    entry.add_to_hass(hass)
    tank = er.async_get(hass).async_get_or_create(
        "number", "xcc", f"{IP}_xcc_tuvpozadovana", config_entry=entry,
        suggested_object_id="xcc_tuvpozadovana",
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert tank.entity_id in _ids(hass, entry)
    assert entry.minor_version == 3  # tried again at the next start
    await hass.config_entries.async_unload(entry.entry_id)


# --- Language -----------------------------------------------------------------
async def test_language_from_configure_wins(hass, xcc_setup):
    entry, _, _ = await xcc_setup(options={"language": "czech"}, language="english")
    name = hass.states.get("number.xcc_tuvpozadovana").attributes["friendly_name"]
    assert "Požadovaná teplota" in name


# --- Schedules, heating curve, buttons ----------------------------------------
async def test_schedule_times_are_settable(hass, xcc_setup):
    entry, coordinator, client = await xcc_setup()
    ids = _ids(hass, entry)
    circuit = [i for i in ids if i.startswith("time.xcc_us_")]
    cooling = [i for i in ids if i.startswith("time.xcc_okruh2_us_")]
    tank = [i for i in ids if i.startswith("time.xcc_tuv1_us_")]
    assert len(circuit) == len(cooling) == len(tank) == 28

    assert hass.states.get("time.xcc_us_mon_ton1").state == "08:00:00"
    assert hass.states.get("time.xcc_tuv1_us_mon_ton1").state == "00:00:00"

    posts = await _press_or_set(
        hass, client, "set_value", "time.xcc_us_mon_ton1", time="06:30:00"
    )
    assert posts == [("OKRUH10.XML", {"__R45006_TIME_Thh:mm": "06:30"})]
    posts = await _press_or_set(
        hass, client, "set_value", "time.xcc_tuv1_us_mon_ton1", time="05:00:00"
    )
    assert posts == [("TUV11.XML", {"__R35396_TIME_Thh:mm": "05:00"})]


async def test_schedule_names_say_day_and_slot(hass, xcc_setup):
    await xcc_setup()
    name = hass.states.get("time.xcc_us_mon_ton1").attributes["friendly_name"]
    assert name.endswith("Attenuation - Monday from 1")
    name = hass.states.get("time.xcc_okruh2_us_sun_toff2").attributes["friendly_name"]
    assert name.endswith("Chlazení Attenuation - Sunday to 2")


async def test_heating_curve_points_are_named_and_settable(hass, xcc_setup):
    entry, _, client = await xcc_setup()
    outside = hass.states.get("number.xcc_to_ek00")
    water = hass.states.get("number.xcc_to_ek01")
    assert float(outside.state) == -13
    assert outside.attributes["friendly_name"].endswith("Equithermal 1 - Outside temp.")
    assert water.attributes["friendly_name"].endswith("Equithermal 1 - Water temp.")
    assert hass.states.get("number.xcc_to_posun") is not None

    posts = await _press_or_set(
        hass, client, "set_value", "number.xcc_to_ek00", value=-15
    )
    assert posts == [("OKRUH20.XML", {"__R44973_SINT_d": "-15"})]


async def test_sanitation_has_run_and_stop(hass, xcc_setup):
    entry, _, client = await xcc_setup()
    run = "button.xcc_main_priorizatorspotreby_prituv_sanitace"
    stop = f"{run}_0"
    assert {run, stop} <= _ids(hass, entry)
    assert hass.states.get(stop).attributes["friendly_name"].endswith("Stop")
    register = {"__R132611.1_BOOL_i"}
    for button, value in ((run, "1"), (stop, "0")):
        posts = await _press_or_set(hass, client, "press", button)
        assert [(page, set(data), list(data.values())) for page, data in posts] == [
            ("TUV11.XML", register, [value])
        ]


# --- Review findings ----------------------------------------------------------
async def test_page_whose_only_block_hangs_on_its_own_value(
    hass, xcc_setup, monkeypatch
):
    """aku.xml: one block, shown when VARIANTAAKUMULACE is 1, a prop only AKU1.XML has."""
    real_fetch = FakeClient.fetch_page

    async def fetch_page(self, page):
        text = await real_fetch(self, page)
        if page == "AKU1.XML":
            head, sep, tail = text.partition('P="VARIANTAAKUMULACE"')
            assert sep
            text = head + sep + tail.replace('VALUE="0"', 'VALUE="1"', 1)
        return text

    monkeypatch.setattr(FakeClient, "fetch_page", fetch_page)
    entry, coordinator, client = await xcc_setup(options={"enabled_pages": ["aku.xml"]})
    assert [m for m in coordinator.entities.values() if m["page"] == "AKU1.XML"]
    assert coordinator.last_missing_pages == []
    # Once shown it is polled like any page, once per poll.
    client.requests.clear()
    coordinator._last_update_time = 0
    await coordinator.async_refresh()
    assert [r.page for r in client.requests].count("AKU1.XML") == 1


async def test_failed_probe_keeps_the_entities_of_its_page(
    hass, fake_controller, monkeypatch
):
    """A timeout on AKU1.XML must not read as "the controller hides this page"."""
    real_fetch = FakeClient.fetch_page

    async def fetch_page(self, page):
        if page == "AKU1.XML":
            self.requests.append(Request("GET", page))
            raise Exception("Failed to fetch AKU1.XML: 500")
        return await real_fetch(self, page)

    monkeypatch.setattr(FakeClient, "fetch_page", fetch_page)
    entry = MockConfigEntry(
        domain="xcc", unique_id=IP, version=1, minor_version=3,
        data=dict(ENTRY_DATA), options={"enabled_pages": ["aku.xml"]},
    )
    entry.add_to_hass(hass)
    tank = er.async_get(hass).async_get_or_create(
        "sensor", "xcc", f"{IP}_xcc_variantaakumulace", config_entry=entry,
        suggested_object_id="xcc_variantaakumulace",
    )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert tank.entity_id in _ids(hass, entry)
    assert entry.minor_version == 3  # tried again at the next start
    client = running(hass, entry).client
    assert [r.page for r in client.requests].count("AKU1.XML") == 1
    await hass.config_entries.async_unload(entry.entry_id)


async def test_hidden_page_is_probed_once_not_every_poll(hass, xcc_setup):
    entry, coordinator, client = await xcc_setup(options={"enabled_pages": ["aku.xml"]})
    assert [r.page for r in client.requests].count("AKU1.XML") == 1
    assert not [m for m in coordinator.entities.values() if m["page"] == "AKU1.XML"]
    client.requests.clear()
    coordinator._last_update_time = 0
    await coordinator.async_refresh()
    assert "AKU1.XML" not in _data_pages(client)


async def test_every_page_ticked_sets_up_cleanly(hass, xcc_setup, caplog):
    form_pages = [
        p.name for p in LIVE_SAMPLE_DATA.glob("*.xml") if p.name != "main.xml"
    ]
    entry, coordinator, _ = await xcc_setup()
    every = [p.url for p in coordinator.menu]
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert len(every) > len(form_pages) / 2

    caplog.clear()
    hass.config_entries.async_update_entry(entry, options={"enabled_pages": every})
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    entry, coordinator, _ = running(hass, entry)
    assert len(coordinator.entities) > 2000

    problems = [
        r.getMessage()[:160] for r in caplog.records
        if r.levelname in ("ERROR", "CRITICAL")
        or "is not a valid unit" in r.getMessage()
        or "non-numeric" in r.getMessage()
    ]
    assert not problems[:5], len(problems)
    broken = [
        e.entity_id for e in registry_entries(hass, entry)
        if e.disabled_by is None and hass.states.get(e.entity_id) is None
    ]
    assert not broken[:5], len(broken)


async def test_no_percent_sensor_has_a_device_class(hass, xcc_setup):
    entry, _, _ = await xcc_setup()
    wrong = [
        s.entity_id for s in hass.states.async_all("sensor")
        if s.attributes.get("unit_of_measurement") == "%"
        and s.attributes.get("device_class")
    ]
    assert not wrong
    assert hass.states.get("sensor.xcc_svykon").attributes["unit_of_measurement"] == "%"


async def test_put_off_cleanup_survives_another_visit_to_configure(
    hass, xcc_setup, monkeypatch
):
    down = set()
    real_fetch = FakeClient.fetch_page

    async def fetch_page(self, page):
        if page in down:
            raise Exception(f"Failed to fetch {page}: 500")
        return await real_fetch(self, page)

    monkeypatch.setattr(FakeClient, "fetch_page", fetch_page)
    entry, coordinator, _ = await xcc_setup()
    aux = {
        e.entity_id for e in registry_entries(hass, entry)
        if (coordinator.entities.get(xcc_id(e)) or {}).get("page") == "BIV1.XML"
    }
    assert aux

    async def configure(**changes):
        form = await hass.config_entries.options.async_init(entry.entry_id)
        ticked = next(k for k in form["data_schema"].schema if k == "pages").default()
        data = {"scan_interval": 120, "language": "english", "pages": ticked}
        untick = changes.pop("untick", None)
        data.update(changes)
        data["pages"] = [p for p in ticked if p != untick]
        await hass.config_entries.options.async_configure(form["flow_id"], data)
        await hass.async_block_till_done()

    down.add("TUV11.XML")
    await configure(untick="biv.xml")
    assert entry.options.get("clean_up_entities") is True  # poll incomplete
    assert aux <= _ids(hass, entry)

    await configure(scan_interval=90)
    assert entry.options.get("clean_up_entities") is True

    down.clear()
    await configure(scan_interval=120)
    assert "clean_up_entities" not in entry.options
    # Some of the page's values are on other pages too and stay, read there.
    left = aux & _ids(hass, entry)
    assert len(left) < len(aux) / 2
    entities = running(hass, entry).coordinator.entities
    assert all(
        entities[xcc_id(e)]["page"] != "BIV1.XML"
        for e in registry_entries(hass, entry)
        if e.entity_id in left
    )


# --- Names and units of settings that share a row ------------------------------
def _switch_on(monkeypatch, *props: str) -> None:
    """Serve these props as 1, so that the blocks hanging on them show."""
    real_fetch = FakeClient.fetch_page

    async def fetch_page(self, page):
        text = await real_fetch(self, page)
        for prop in props:
            head, sep, tail = text.partition(f'P="{prop}"')
            if sep:
                text = head + sep + tail.replace('VALUE="0"', 'VALUE="1"', 1)
        return text

    monkeypatch.setattr(FakeClient, "fetch_page", fetch_page)


async def test_a_label_names_the_field_it_stands_next_to(hass, xcc_setup, monkeypatch):
    """A row like ``<hysteresis> "Hysteresis" <setpoint>``: up to 2.1.0 the
    setpoint was the one called Hysteresis."""
    _switch_on(monkeypatch, "TEPLOTNIVYSTUPYSTATUS-DATA0-VIDITELNE")
    await xcc_setup(options={"enabled_pages": ["tepvys.xml"]})

    def name(entity_id: str) -> str:
        return hass.states.get(entity_id).attributes["friendly_name"]

    output = "xcc_teplotnivystupy_parameters0"
    assert "Switching temp. - Hysteresis" in name(f"number.{output}_hystereze")
    assert "Hysteresis" not in name(f"number.{output}_nastaveno")
    assert "switching on - OFF" in name(f"sensor.{output}_minrozepnuti")
    assert "- OFF" not in name(f"sensor.{output}_minsepnuti")
    assert "Requested temperature - Maximum" in name("number.xcc_tuvpozadovana")
    assert "Requested temperature - Minimum" in name("number.xcc_tuvminimalni")


async def test_labels_before_their_fields_and_table_headers():
    """A row that starts with a label names the field after it ("Day", day).
    The column labels above the heating curve name no field of their own row."""
    descriptors = {
        page: read_sample_xml(LIVE_SAMPLE_DATA / page) for page in ("casok.xml", "okruh.xml")
    }
    configs = XCCDescriptorParser(ignore_visibility=True).parse_descriptor_files(descriptors)
    assert configs["ZEBRIKYDATESTARTD0"]["friendly_name"].startswith("Datum zapnutí - Den")
    assert configs["ZEBRIKYDATESTARTM0"]["friendly_name"].startswith("Datum zapnutí - Měsíc")
    assert configs["TO-POSUN"]["friendly_name_en"] == "Curve shift"


async def test_labels_grouped_ahead_of_their_fields():
    """No captured page has it, but another firmware's may: A, B, x, y."""
    page = (
        '<page><block data="X1"><row text="Row" text_en="Row">'
        '<label text="A" text_en="A"/><label text="B" text_en="B"/>'
        '<number prop="X"/><number prop="Y"/></row></block></page>'
    )
    configs = XCCDescriptorParser(ignore_visibility=True).parse_descriptor_files({"x.xml": page})
    assert [configs[p]["friendly_name_en"] for p in ("X", "Y")] == ["Row - A", "Row - B"]


async def test_the_other_celsius_spelling_is_a_temperature(hass, xcc_setup, monkeypatch):
    """fve.xml writes the load switching temperatures with U+02DA, not U+00B0."""
    _switch_on(monkeypatch, "WEB-FVEKASKADAV0", "FVE-ENABLED")
    await xcc_setup()
    actual = hass.states.get("sensor.xcc_fvestats_cascadecontrol0_acttemp")
    assert actual.attributes["unit_of_measurement"] == "\u00b0C"
    assert actual.attributes["device_class"] == "temperature"
    wanted = hass.states.get("number.xcc_fve_cascadeconfig0_reqtemp")
    assert wanted.attributes["unit_of_measurement"] == "\u00b0C"
