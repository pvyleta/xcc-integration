"""Per-zone (MZO room zone) entities.

``mzona.xml`` describes one zone and every ``MZONA1<n>.XML`` publishes the same
prop names on its own registers, so each zone's props are namespaced to
``MZONA<n>-*``. Fixtures are a same-moment capture of zones 0-2 from a
controller with no zone in use.
"""

import importlib.util
import os
import re
import sys
from pathlib import Path
from types import ModuleType

import pytest

from tests.sample_io import read_sample_xml

_XCC_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "custom_components", "xcc")
)


def _load_module(name: str, filename: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, os.path.join(_XCC_DIR, filename))
    assert spec and spec.loader, f"cannot load {filename}"
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# descriptor_parser first: xcc_client falls back to a top-level import of it.
_descriptor_parser = _load_module("descriptor_parser", "descriptor_parser.py")
_const = _load_module("_xcc_const_zone", "const.py")
_entity_helpers = _load_module("_xcc_entity_helpers_zone", "entity_helpers.py")
_xcc_client = _load_module("_xcc_client_zone", "xcc_client.py")
_value_writer = _load_module("_xcc_value_writer_zone", "value_writer.py")

parse_xml_entities = _xcc_client.parse_xml_entities
qualify_zone_prop = _xcc_client.qualify_zone_prop
unqualify_zone_prop = _xcc_client.unqualify_zone_prop
mzona_data_page = _xcc_client.mzona_data_page
zone_from_mzona_page = _xcc_client.zone_from_mzona_page
process_entities = _entity_helpers.process_entities
resolve_write_target = _value_writer.resolve_write_target
number_step = _entity_helpers.number_step
zone_of_prop = _entity_helpers.zone_of_prop

SAMPLE_DIR = Path(__file__).parent / "sample_data"
ZONE_PAGES = ("MZONA10.XML", "MZONA11.XML", "MZONA12.XML")
Z = "MULTIZONOVEOVLADANI-ZONA-"
S = "MULTIZONOVEOVLADANISTATS-ZONA-"


def _entity_configs() -> dict:
    configs = _descriptor_parser.XCCDescriptorParser().parse_descriptor_files(
        {"mzona.xml": read_sample_xml(SAMPLE_DIR / "mzona.xml")}
    )
    configs.update(_const.DESCRIPTOR_OVERRIDES)
    return configs


def _raw_entities(pages=ZONE_PAGES, rename=None) -> list:
    raw = []
    for page in pages:
        content = read_sample_xml(SAMPLE_DIR / page)
        if rename and page in rename:
            content = re.sub(
                r'(<INPUT P="PAGENAME"[^>]*VALUE=")[^"]*"',
                rf'\g<1>{rename[page]}"',
                content,
            )
        raw += parse_xml_entities(content, page)
    return raw


def _pipeline(**kwargs):
    return process_entities(_raw_entities(**kwargs), _entity_configs(), language="english")


class TestZoneProps:
    @pytest.mark.parametrize(
        ("page_prop", "zone", "expected"),
        [
            (f"{Z}POZADOVANA", 0, "MZONA0-POZADOVANA"),
            (f"{Z}POZADOVANA", 4, "MZONA4-POZADOVANA"),
            (f"{S}TEPLOTA", 2, "MZONA2-STATS-TEPLOTA"),
            ("PAGENAME", 1, "MZONA1-PAGENAME"),
            ("SVENKU", 1, "SVENKU"),
            (f"{Z}POZADOVANA", None, f"{Z}POZADOVANA"),
        ],
    )
    def test_qualify(self, page_prop, zone, expected):
        assert qualify_zone_prop(page_prop, zone) == expected

    @pytest.mark.parametrize("page_prop", [f"{Z}POZADOVANA", f"{S}OUTPUT", "ICONNO"])
    def test_round_trip(self, page_prop):
        bases, zone = unqualify_zone_prop(qualify_zone_prop(page_prop, 3))
        assert zone == 3
        assert page_prop in bases

    def test_stats_and_settings_never_collide(self):
        # UTLUM exists both as a setting and as a status flag.
        assert qualify_zone_prop(f"{Z}UTLUM", 0) != qualify_zone_prop(f"{S}UTLUM", 0)

    def test_pages(self):
        assert mzona_data_page(4) == "MZONA14.XML"
        assert zone_from_mzona_page("mzona112.xml") == 12
        assert zone_from_mzona_page("OKRUH10.XML") is None
        assert unqualify_zone_prop("OKRUH1-KONSTANTA") == (("OKRUH1-KONSTANTA",), None)


class TestZonePipeline:
    def test_every_zone_keeps_its_own_registers(self):
        raw = _raw_entities()
        registers = {
            e["attributes"]["field_name"]: e["attributes"]["internal_name"]
            for e in raw
            if e["attributes"]["field_name"].endswith("-POZADOVANA")
        }
        assert set(registers) == {f"MZONA{n}-POZADOVANA" for n in range(3)}
        numbers = sorted(int(re.search(r"R(\d+)_", r).group(1)) for r in registers.values())
        # Issue 14: the zone register blocks sit 347 apart.
        assert [b - a for a, b in zip(numbers, numbers[1:])] == [347, 347]

    def test_no_bare_zone_prop_survives(self):
        _, meta = _pipeline()
        leaked = [m["prop"] for m in meta.values() if "MULTIZONOVEOVLADANI" in m["prop"]]
        assert not leaked

    @pytest.mark.parametrize(
        ("suffix", "bucket"),
        [
            ("pozadovana", "numbers"),
            ("hystereze", "numbers"),
            ("utlum", "numbers"),
            ("povoleni", "switches"),
            ("rezim", "selects"),
            ("utlumrezim", "selects"),
            ("stats_teplota", "sensors"),
            ("stats_output", "sensors"),
            ("stats_ok", "binary_sensors"),
            ("stats_utlum", "binary_sensors"),
        ],
    )
    def test_entity_types_match_across_zones(self, suffix, bucket):
        data, meta = _pipeline()
        for zone in range(3):
            entity_id = f"xcc_mzona{zone}_{suffix}"
            assert entity_id in data[bucket], entity_id
            assert meta[entity_id]["device"] == "MZONA"

    def test_names_use_default_zone_label(self):
        data, _ = _pipeline()
        assert (
            data["numbers"]["xcc_mzona0_pozadovana"]["name"]
            == "Zone 1 Requested room temperature"
        )
        assert data["numbers"]["xcc_mzona2_hystereze"]["name"] == (
            "Zone 3 Room temperature hysteresis"
        )

    def test_names_use_the_zone_page_name(self):
        data, _ = _pipeline(rename={"MZONA11.XML": "Koupelna"})
        assert (
            data["numbers"]["xcc_mzona1_pozadovana"]["name"]
            == "Koupelna Requested room temperature"
        )
        assert data["numbers"]["xcc_mzona0_pozadovana"]["name"].startswith("Zone 1 ")

    def test_zone_of_prop(self):
        assert zone_of_prop("MZONA12-POZADOVANA") == 12
        assert zone_of_prop("OKRUH1-POZADOVANA") is None


class TestZoneWriteRouting:
    @pytest.mark.parametrize("zone", [0, 1, 2])
    def test_zone_entity_writes_its_own_register_on_its_own_page(self, zone):
        page = mzona_data_page(zone)
        expected = re.search(
            rf'<INPUT P="{Z}POZADOVANA" NAME="([^"]+)"',
            read_sample_xml(SAMPLE_DIR / page),
        ).group(1)
        _, metadata = _pipeline()

        target = resolve_write_target(f"xcc_mzona{zone}_pozadovana", metadata)

        assert (target.page, target.register) == (page, expected)
