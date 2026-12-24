"""Run the integration inside a real Home Assistant, against tests/sample_data.

Only the HTTP layer is fake: discovery, parsing, the coordinator, the entities
and ``XCCClient.write_register`` are the shipped code. Usage::

    from tests.ha_harness import xcc_setup  # noqa: F401  (pytest fixture)

    async def test_something(hass, xcc_setup):
        entry, coordinator, client = await xcc_setup()

``client.requests`` lists every request in order, as ``Request(method, page,
data)``. Set ``client.post_status = 500`` to make the controller refuse writes.
A reload creates a new coordinator and client: fetch them with ``running()``.

Import this module only after ``pytest.importorskip("homeassistant")``.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, NamedTuple
from unittest.mock import patch

import pytest
import pytest_asyncio
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.xcc import xcc_client
from custom_components.xcc.config_flow import XCCConfigFlow
from tests.sample_io import read_sample_xml

IP = "192.168.0.50"
ENTRY_DATA = {
    "ip_address": IP,
    "username": "xcc",
    "password": "xcc",
    "scan_interval": 120,
    "language": "english",
    "entity_type": "integration",
}

_SAMPLE_DATA = Path(__file__).parent / "sample_data"
LIVE_SAMPLE_DATA = _SAMPLE_DATA / "live"
# Both files are captured login pages, not data.
_NOT_SERVED = {"SPOT1.XML", "LOGIN.XML"}

_real_sleep = asyncio.sleep


class Request(NamedTuple):
    method: str
    page: str  # for a POST, the full URL
    data: dict[str, str] | None = None


class Running(NamedTuple):
    entry: MockConfigEntry
    coordinator: Any
    client: "FakeClient"


class _FakeResponse:
    def __init__(self, status: int) -> None:
        self.status = status

    async def __aenter__(self) -> "_FakeResponse":
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def read(self) -> bytes:
        return b"<ok/>"


class _FakeSession:
    """The part of aiohttp.ClientSession that ``XCCClient.write_register`` uses."""

    closed = False

    def __init__(self, client: "FakeClient") -> None:
        self._client = client

    def post(self, url: str, data: dict[str, str]) -> _FakeResponse:
        self._client.requests.append(Request("POST", url, dict(data)))
        return _FakeResponse(self._client.post_status)

    async def close(self) -> None:
        self.closed = True


class FakeClient(xcc_client.XCCClient):
    """XCCClient that reads pages from tests/sample_data and records requests."""

    # Set on a subclass to make connecting fail (see test_e2e_setup.py).
    connect_error: Exception | None = None
    # tests/sample_data is an older capture with circuit 0 only enabled;
    # LIVE_SAMPLE_DATA is every page of one controller on 2026-12-24.
    sample_dir: Path = _SAMPLE_DATA

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.requests: list[Request] = []
        self.post_status = 200

    @property
    def posts(self) -> list[Request]:
        return [r for r in self.requests if r.method == "POST"]

    async def connect(self) -> None:
        if self.connect_error is not None:
            raise self.connect_error
        self.session = _FakeSession(self)

    async def fetch_page(self, page: str) -> str:
        self.requests.append(Request("GET", page))
        path = self.sample_dir / page.split("?")[0]
        if path.name in _NOT_SERVED or not path.exists():
            raise xcc_client.XCCPageNotFound(f"Failed to fetch {page}: 404")
        return read_sample_xml(path)


async def _no_delay(_seconds: float = 0, result: Any = None) -> Any:
    """asyncio.sleep without the wait; it must still yield to the event loop."""
    return await _real_sleep(0, result)


def running(hass, entry: MockConfigEntry) -> Running:
    """The entry with its current coordinator and client."""
    coordinator = hass.data["xcc"][entry.entry_id]
    return Running(entry, coordinator, coordinator._client)


def registry_entries(hass, entry: MockConfigEntry, *domains: str) -> list[er.RegistryEntry]:
    """Registry entries of the config entry, optionally of some domains only."""
    entries = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    return [e for e in entries if not domains or e.domain in domains]


def xcc_id(registry_entry: er.RegistryEntry) -> str:
    """Key of the entity in the ``coordinator.data`` buckets, e.g. ``xcc_svenku``."""
    return registry_entry.unique_id.removeprefix(f"{IP}_")


def fail_if_any(problems: list[str], what: str) -> None:
    """Fail once for a whole list of entities: the count and the first few."""
    if problems:
        shown = "\n  ".join(problems[:8])
        pytest.fail(f"{len(problems)} {what}:\n  {shown}", pytrace=False)


@pytest.fixture
def fake_controller(enable_custom_integrations):
    """Replace the HTTP client for the whole test; yields the FakeClient class."""
    with (
        patch.object(xcc_client, "XCCClient", FakeClient),
        patch.object(asyncio, "sleep", _no_delay),
    ):
        yield FakeClient


@pytest_asyncio.fixture
async def xcc_setup(hass, fake_controller):
    """Return ``setup(options=None, **data)``; unloads the entries afterwards."""
    entries: list[MockConfigEntry] = []

    async def setup(options: dict[str, Any] | None = None, **data: Any) -> Running:
        entry = MockConfigEntry(
            domain="xcc",
            unique_id=IP,
            version=XCCConfigFlow.VERSION,
            minor_version=XCCConfigFlow.MINOR_VERSION,
            data={**ENTRY_DATA, **data},
            options=options or {},
        )
        entry.add_to_hass(hass)
        entries.append(entry)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        return running(hass, entry)

    yield setup

    for entry in entries:
        if entry.state is ConfigEntryState.LOADED:
            await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
