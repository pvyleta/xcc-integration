"""A write must reach the register and page the entity was read from."""

import pytest

pytest.importorskip("homeassistant")

from custom_components.xcc.value_writer import resolve_property
from custom_components.xcc.xcc_client import (
    XCCClient,
    unqualify_circuit_prop,
    unqualify_zone_prop,
)
from tests.pipeline import build_pipeline

WRITABLE_BUCKETS = ("switches", "numbers", "selects", "buttons")
IP = "192.0.2.1"


@pytest.fixture(scope="module")
def pipeline():
    return build_pipeline()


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


def _client(status=200, pages=None):
    """A client with a fake session; fetching is only allowed if ``pages`` is given."""
    client = XCCClient(IP)
    client.session = _Session(status)
    client.fetched = []

    async def fetch_page(page):
        client.fetched.append(page)
        return (pages or {})[page]

    client.fetch_page = fetch_page
    return client


def _writable(processed):
    for bucket in WRITABLE_BUCKETS:
        yield from processed[bucket].items()


def _first_number(processed, prop_prefix):
    for entity_id, entry in processed["numbers"].items():
        if entry["prop"].startswith(prop_prefix):
            return entity_id, entry
    raise AssertionError(f"no number entity starting with {prop_prefix}")


def test_every_writable_entity_resolves_to_its_own_register(pipeline):
    configs, processed, _ = pipeline
    mismatches = []
    for entity_id, entry in _writable(processed):
        result = resolve_property(entity_id, processed, configs)
        got = (result.prop, result.internal_name, getattr(result, "page", None))
        want = (entry["prop"], entry["attributes"]["internal_name"], entry["page"])
        if got != want:
            mismatches.append((entity_id, got, want))
    assert not mismatches, f"{len(mismatches)} mismatches, e.g. {mismatches[:3]}"


@pytest.mark.asyncio
async def test_every_writable_entity_posts_once_to_its_page(pipeline):
    configs, processed, _ = pipeline
    failures = []
    for entity_id, entry in _writable(processed):
        result = resolve_property(entity_id, processed, configs)
        client = _client()
        try:
            ok = await client.set_value(
                result.prop,
                "1",
                internal_name=result.internal_name,
                page=getattr(result, "page", None),
            )
        except TypeError as err:  # set_value has no ``page`` argument
            pytest.fail(str(err))
        want = [
            (f"http://{IP}/{entry['page']}", {entry["attributes"]["internal_name"]: "1"})
        ]
        if not ok or client.session.posts != want or client.fetched:
            failures.append((entity_id, client.session.posts, client.fetched))
    assert not failures, f"{len(failures)} bad writes, e.g. {failures[:3]}"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("prop", "page"),
    [("TUVPOZADOVANA", "TUV11.XML"), ("FVE-USEMODE", "FVE4.XML")],
)
async def test_set_value_without_page_still_routes_by_name(pipeline, prop, page):
    _, _, pages = pipeline
    client = _client(pages=pages)
    assert await client.set_value(prop, "1")
    assert [url for url, _ in client.session.posts] == [f"http://{IP}/{page}"]
    assert client.fetched == [page]


@pytest.mark.parametrize(
    ("prefix", "page"), [("OKRUH1-", "OKRUH11.XML"), ("MZONA0-", "MZONA10.XML")]
)
def test_namespaced_prop_resolves_to_its_own_page(pipeline, prefix, page):
    configs, processed, pages = pipeline
    entity_id, entry = _first_number(processed, prefix)
    result = resolve_property(entity_id, processed, configs)

    assert result.page == page
    assert result.internal_name == entry["attributes"]["internal_name"]
    # The register is the one that page declares, not circuit/zone 0's.
    unqualify = unqualify_circuit_prop if prefix.startswith("OKRUH") else unqualify_zone_prop
    page_props, _ = unqualify(result.prop)
    names = XCCClient(IP)._extract_name_mapping_from_xml(pages[page])
    assert result.internal_name in [names.get(prop) for prop in page_props]


@pytest.mark.asyncio
async def test_set_value_reports_http_500(pipeline):
    client = _client(status=500)
    assert not await client.set_value("TUVPOZADOVANA", "1", internal_name="__R1_REAL_.1f")
    assert len(client.session.posts) == 1
