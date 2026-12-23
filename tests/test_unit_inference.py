"""Units come from what the descriptor states before any word matching.

Expected values are pinned against the captured descriptors: each group is a
case the keyword heuristics got wrong (a flag borrowing its row's quantity, a
table cell reading the wrong header, an explicit ``unit=""`` being overruled).
"""
import importlib.util
from pathlib import Path

import pytest

# Loaded by path: importing the package pulls in Home Assistant.
_spec = importlib.util.spec_from_file_location(
    "xcc_descriptor_parser_units",
    Path(__file__).parents[1] / "custom_components/xcc/descriptor_parser.py",
)
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
XCCDescriptorParser = _module.XCCDescriptorParser
from tests.sample_io import read_sample_xml

SAMPLES = Path(__file__).parent / "sample_data"


@pytest.fixture(scope="module")
def configs():
    descriptors = {
        name: read_sample_xml(SAMPLES / name)
        for name in ("okruh.xml", "biv.xml", "fve.xml", "tuv1.xml", "mzona.xml")
    }
    return XCCDescriptorParser().parse_descriptor_files(descriptors)


def _unit(configs, prop):
    return configs[prop].get("unit") or ""


@pytest.mark.parametrize("prop", [
    # equithermal curve: [water temp, outside temp] columns
    "TO-EK00", "TO-EK01", "TO-EK110", "TO-EK111", "TO-POSUN",
    # floor-drying steps: water temperature column
    "NAT0-T", "NAT11-T",
    # PV overheating table: "Overheat by"
    "TO-FVEPRETOPENI-T",
    # limits and hystereses the row title already got right
    "BIVALENCEVENKOVNI", "BIVALENCEVENKOVNIHYSTEREZE",
    "ALTERNATIVNIREZIMHYSTEREZE", "ALTERNATIVNIREZIMVENKOVNIHYSTEREZE",
    "FVE-SSR-OUTPUT0-HYSTEREZE", "TO-ADAPTACE-HYSTEREZEL",
    "MULTIZONOVEOVLADANI-ZONA-POZADOVANA", "TOPNEOKRUHYADAPTACEOUT",
])
def test_temperatures(configs, prop):
    assert _unit(configs, prop) == "°C"


@pytest.mark.parametrize("prop", [
    # explicit unit="" on the controller
    "FVE-CASCADECONFIG0-PRIO", "TO-FVEPRETOPENI-PRIORITA",
    "TOPNEOKRUHYIN3-FVEPRETOPENI-PRIORITA", "NAT0-CAS",
    # flags and enumerations sharing a row with a quantity
    "FVESTATS-PREFERPROFIT", "FVM0-FEEDLIMIT-ENABLED", "TUVEXTERNIVYSTUP",
    "OKRUHSPOTSTATS3-BOOST", "MAIN-ALTERNATIVNIREZIM-OUT",
    "MAIN-HYSTBIVALENCEVENKOVNI-OUT", "TO-CONFIG-CHLAZENI",
    # names
    "FVE-CASCADECONFIG0-NAZEV",
    # "CAS" inside "POCASI" (weather) is not a time
    "TOPNEOKRUHYOUT-POCASIVLIV",
])
def test_no_unit(configs, prop):
    assert _unit(configs, prop) == ""


def test_explicit_units_and_hour_counts_survive(configs):
    assert _unit(configs, "FVE-MAXPOCETODLOZENYCHHODIN") == "h"
    assert _unit(configs, "TO-FVEPRETOPENI-PREBYTEK") == "W"
    assert _unit(configs, "FVE-PREFERPROFITPRICE") == "€/MWh"
