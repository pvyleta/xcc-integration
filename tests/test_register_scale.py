"""A descriptor ``multi`` scales the register: kW on the page, W in the register."""

import pytest

pytest.importorskip("homeassistant")

from custom_components.xcc.entity_helpers import register_scale
from tests.ha_harness import FakeClient, fake_controller, xcc_setup  # noqa: F401
from tests.pipeline import build_pipeline


def _entity(domain, prop):
    return f"{domain}.xcc_{prop.lower().replace('-', '_')}"


# fve.xml: <number multi="3" unit="kW" .../>; FVE4.XML holds 10000.0 and 2500.0.
SCALED_NUMBERS = {
    "FVE-PEAKSHAVINGMAXPOWER": 10.0,
    "FVE-CHARGEATCHEAPCHRGPOWER": 2.5,
    "FVE-FEEDLIMITCONFIG-POWERLIMIT": 0.0,
    "FVE-FEEDLIMITCONFIG-PRICELIMIT": 0.0,
}
SCALED_SENSORS = ("FVM0-FEEDLIMIT-LIMITVALUE", "FVM1-FEEDLIMIT-LIMITVALUE")


def test_descriptor_multi_reaches_the_entity_config():
    configs, _, _ = build_pipeline()
    for prop in (*SCALED_NUMBERS, *SCALED_SENSORS):
        assert register_scale(configs[prop]) == 1000, prop
    scaled = {prop for prop, config in configs.items() if register_scale(config) != 1}
    assert scaled == {*SCALED_NUMBERS, *SCALED_SENSORS}


@pytest.mark.parametrize(
    ("config", "scale"),
    [(None, 1), ({}, 1), ({"multi": 0}, 1), ({"multi": None}, 1), ({"multi": 3}, 1000)],
)
def test_register_scale(config, scale):
    assert register_scale(config) == scale


async def test_scaled_numbers_show_the_controllers_kw(hass, xcc_setup):
    await xcc_setup()
    for prop, shown in SCALED_NUMBERS.items():
        state = hass.states.get(_entity("number", prop))
        assert state is not None, prop
        assert float(state.state) == shown, prop
        assert state.attributes["unit_of_measurement"] == "kW"
        assert state.attributes["step"] == 0.1


async def test_scaled_number_writes_register_units(hass, xcc_setup):
    running = await xcc_setup()
    entity_id = _entity("number", "FVE-CHARGEATCHEAPCHRGPOWER")

    await hass.services.async_call(
        "number", "set_value", {"entity_id": entity_id, "value": 3.3}, blocking=True
    )

    (post,) = running.client.posts
    assert post.page.endswith("/FVE4.XML")
    assert post.data == {"__R69660_REAL_.1f": "3300.0"}


async def test_scaled_sensor_shows_kw(hass, xcc_setup, monkeypatch):
    served = FakeClient.fetch_page
    register = 'P="FVM0-FEEDLIMIT-LIMITVALUE" NAME="__R19860_REAL_.1f" VALUE='

    async def fetch_page(self, page):
        xml = await served(self, page)
        assert page != "FVE4.XML" or f'{register}"0.0"' in xml
        return xml.replace(f'{register}"0.0"', f'{register}"4200.0"')

    monkeypatch.setattr(FakeClient, "fetch_page", fetch_page)
    await xcc_setup()
    state = hass.states.get(_entity("sensor", "FVM0-FEEDLIMIT-LIMITVALUE"))
    assert float(state.state) == 4.2
