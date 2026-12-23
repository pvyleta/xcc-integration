"""The default polling interval."""

import pytest

pytest.importorskip("homeassistant")

from custom_components.xcc.const import DEFAULT_POLL_TIMEOUT, DEFAULT_SCAN_INTERVAL


def test_default_scan_interval():
    assert DEFAULT_SCAN_INTERVAL == 120


def test_a_poll_fits_into_the_default_interval():
    assert DEFAULT_POLL_TIMEOUT < DEFAULT_SCAN_INTERVAL
