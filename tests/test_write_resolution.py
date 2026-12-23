"""A write goes to the register and page the entity was read from."""

import re

import pytest

pytest.importorskip("homeassistant")

from custom_components.xcc.value_writer import (
    format_register_value,
    resolve_write_target,
)
from custom_components.xcc.xcc_client import XCCClient
from tests.pipeline import build_entity_map, build_pipeline

WRITABLE_BUCKETS = ("switches", "numbers", "selects", "buttons")
IP = "192.0.2.1"


@pytest.fixture(scope="module")
def pipeline():
    return build_pipeline()


@pytest.fixture(scope="module")
def entity_map():
    return build_entity_map()


def _inputs(xml):
    """``{register NAME: prop}`` as the page itself declares them."""
    return {
        name: prop
        for prop, name in re.findall(r'<INPUT P="([^"]+)" NAME="([^"]+)"', xml)
    }


def test_every_writable_entity_resolves_to_a_register_its_page_declares(
    pipeline, entity_map
):
    _, processed, pages = pipeline
    problems = []
    count = 0
    for bucket in WRITABLE_BUCKETS:
        for entity_id, entry in processed[bucket].items():
            count += 1
            target = resolve_write_target(entity_id, entity_map)
            if target is None:
                problems.append((entity_id, "no target"))
                continue
            page_prop = _inputs(pages[target.page]).get(target.register)
            # A circuit or zone page declares the bare prop; the entity carries
            # it namespaced (OKRUH1-X, MZONA0-X), ending in the same name.
            if page_prop is None or not (
                target.prop == page_prop
                or target.prop.endswith("-" + page_prop.split("-")[-1])
            ):
                problems.append((entity_id, target, page_prop))
            elif (target.prop, target.page) != (entry["prop"], entry["page"]):
                problems.append((entity_id, target, entry["page"]))
    assert count > 500
    assert not problems, f"{len(problems)} of {count}, e.g. {problems[:3]}"


@pytest.mark.parametrize(
    ("entity_id", "page", "register"),
    [
        # SOCMODE and MANUALSOC are inputs on FVE4.XML; only the monthly
        # SOCCURVE setpoints live on FVESOC1.XML (routing bug of v1.15.12).
        ("select.xcc_fve_socconfig_socmode", "FVE4.XML", "__R69665_USINT_u"),
        ("number.xcc_fve_socconfig_manualsoc", "FVE4.XML", "__R69678_USINT_u"),
        ("xcc_fve_socconfig_soccurve0", "FVESOC1.XML", None),
        ("xcc_fve_socconfig_soccurve11", "FVESOC1.XML", None),
        # Pages the old keyword routing never reached.
        ("xcc_fve_config_meniceconfig_komunikovat", "FVEINV10.XML", "__R69297.0_BOOL_i"),
    ],
)
def test_known_registers(entity_map, entity_id, page, register):
    target = resolve_write_target(entity_id, entity_map)
    assert target.page == page
    if register is not None:
        assert target.register == register


@pytest.mark.parametrize(
    "page", ["BIV1.XML", "NAST1.XML", "NAST2.XML", "NAST3.XML", "STAVJED1.XML"]
)
def test_pages_without_a_keyword_have_writable_entities(pipeline, entity_map, page):
    _, processed, _ = pipeline
    on_page = [
        entity_id
        for bucket in WRITABLE_BUCKETS
        for entity_id, entry in processed[bucket].items()
        if entry["page"] == page
    ]
    assert on_page, f"sample {page} yields no writable entity"
    assert all(resolve_write_target(e, entity_map).page == page for e in on_page)


def test_unknown_entity_has_no_target(entity_map):
    assert resolve_write_target("number.xcc_no_such_thing", entity_map) is None
    assert resolve_write_target("number.xcc_tuvpozadovana", {}) is None
    assert resolve_write_target("number.xcc_tuvpozadovana", None) is None


def test_entity_without_a_register_has_no_target():
    entity_map = {
        "xcc_x": {"prop": "X", "page": "TUV11.XML", "data": {"attributes": {}}}
    }
    assert resolve_write_target("xcc_x", entity_map) is None


@pytest.mark.parametrize(
    ("register", "value", "sent"),
    [
        ("__R69626_USINT_u", 3.0, "3"),
        ("__R1_INT_d", "-5.0", "-5"),
        ("__R1_UDINT_u", 70000.0, "70000"),
        ("__R44907.0_BOOL_i", "1", "1"),
        ("__R69632_REAL_.1f", 21.5, "21.5"),
        ("__R69632_REAL_.1f", 21, "21.0"),
        ("__R1_REAL_.0f", 9.0, "9"),
        ("__R1_REAL_.1f", 2500.0000001, "2500.0"),
        # Not for this module to judge: passed on as given.
        ("__R1_USINT_u", 2.5, "2.5"),
        ("__R1_TIME_Thh:mm", "06:30", "06:30"),
        ("__R1_STRING_s", "abc", "abc"),
        ("odd", 4.0, "4.0"),
    ],
)
def test_value_follows_the_register_format(register, value, sent):
    assert format_register_value(register, value) == sent


class _Response:
    def __init__(self, status):
        self.status = status

    async def read(self):
        return b"<ok/>"

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _Session:
    def __init__(self, status=200):
        self.status = status
        self.posts = []

    def post(self, url, data=None):
        self.posts.append((url, data))
        return _Response(self.status)


@pytest.mark.asyncio
async def test_write_register_posts_once_to_the_page_given():
    client = XCCClient(IP)
    client.session = _Session()
    assert await client.write_register("NAST2.XML", "__R1_REAL_.1f", "4.5")
    assert client.session.posts == [(f"http://{IP}/NAST2.XML", {"__R1_REAL_.1f": "4.5"})]


@pytest.mark.asyncio
async def test_write_register_reports_http_500():
    client = XCCClient(IP)
    client.session = _Session(status=500)
    assert not await client.write_register("TUV11.XML", "__R1_REAL_.1f", "1")
    assert len(client.session.posts) == 1
