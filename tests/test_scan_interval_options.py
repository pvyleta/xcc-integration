"""The interval set under Configure (entry.options) must reach the coordinator."""
import importlib.util
from pathlib import Path

XCC = Path(__file__).parents[1] / "custom_components" / "xcc"
_spec = importlib.util.spec_from_file_location("xcc_entity_helpers_scan", XCC / "entity_helpers.py")
helpers = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(helpers)


def test_options_win_over_setup_data():
    assert helpers.configured_scan_interval({"scan_interval": 120}, {"scan_interval": 30}, 120) == 30


def test_setup_data_used_until_configure_is_touched():
    assert helpers.configured_scan_interval({"scan_interval": 60}, {}, 120) == 60


def test_default_when_neither_is_set():
    assert helpers.configured_scan_interval({}, {}, 120) == 120


def test_coordinator_reads_the_interval_through_the_helper():
    source = (XCC / "coordinator.py").read_text(encoding="utf-8")
    assert "configured_scan_interval(" in source
    assert "entry.data.get(CONF_SCAN_INTERVAL" not in source


def test_options_flow_and_helper_agree_on_the_key():
    const = (XCC / "const.py").read_text(encoding="utf-8")
    assert 'CONF_SCAN_INTERVAL: Final = "scan_interval"' in const
