"""pages.py: the menu, the page choice and block visibility, on a live capture."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from tests.sample_io import read_sample_xml

_ROOT = Path(__file__).parent.parent
LIVE = Path(__file__).parent / "sample_data" / "live"

_spec = importlib.util.spec_from_file_location(
    "xcc_pages_under_test", _ROOT / "custom_components" / "xcc" / "pages.py"
)
pages = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = pages
_spec.loader.exec_module(pages)


@pytest.fixture(scope="module")
def menu():
    return pages.parse_menu(read_sample_xml(LIVE / "main.xml"))


def _page(menu, url):
    return next(p for p in menu if p.url == url)


def test_menu_lists_every_page_once_in_order(menu):
    urls = [p.url for p in menu]
    assert len(urls) == len(set(urls)) == 56
    assert urls[:3] == ["okruh.xml?page=0", "okruh.xml?page=1", "okruh.xml?page=2"]
    assert urls[-1] == "spot.xml"


def test_in_use_follows_the_enable_bit(menu):
    in_use = {p.url for p in menu if p.in_use}
    assert in_use == {
        "okruh.xml?page=0", "okruh.xml?page=2", "tuv1.xml", "biv.xml",
        "fve.xml", "pocasi.xml",
    }


def test_page_names_and_index(menu):
    cooling = _page(menu, "okruh.xml?page=2")
    assert cooling.name == cooling.name_en == "Chlazení"  # the user's own name
    assert (cooling.descriptor, cooling.index) == ("okruh.xml", "2")
    tank = _page(menu, "tuv1.xml")
    assert tank.index == ""
    assert tank.label(english=False) == "Teplá voda (tuv1.xml)"
    assert _page(menu, "biv.xml").label(english=True) == "Auxiliary source (biv.xml)"


def test_unlisted_pages_are_added_once(menu):
    extra = pages.unlisted_pages(menu)
    assert [p.url for p in extra] == list(pages.UNLISTED_PAGES)
    assert pages.unlisted_pages(menu + extra) == []


def test_selection_is_the_verdict_plus_overrides(menu):
    full = menu + pages.unlisted_pages(menu)
    default = {p.url for p in pages.selected_pages(full, {})}
    assert "tuv2.xml" not in default and "fve.xml" in default

    chosen = (default | {"tuv2.xml"}) - {"fve.xml", "stavjed.xml"}
    overrides = pages.selection_overrides(full, chosen)
    assert overrides == {"enabled_pages": ["tuv2.xml"], "disabled_pages": ["fve.xml"]}
    # stavjed.xml cannot be dropped.
    assert {p.url for p in pages.selected_pages(full, overrides)} == chosen | {"stavjed.xml"}
    # The default choice stores nothing, so the controller's verdict keeps
    # deciding: a circuit enabled later is read without a visit to Configure.
    assert pages.selection_overrides(full, default) == {
        "enabled_pages": [], "disabled_pages": [],
    }


def test_blocks_name_their_data_pages(menu):
    tank = pages.blocks_of(_page(menu, "tuv1.xml"), read_sample_xml(LIVE / "tuv1.xml"))
    assert {b.data_page for b in tank} == {"TUV11.XML", "TUV12.XML", "TUV13.XML"}
    cooling = pages.blocks_of(
        _page(menu, "okruh.xml?page=2"), read_sample_xml(LIVE / "okruh.xml")
    )
    assert {b.data_page for b in cooling} == {"OKRUH12.XML", "OKRUH22.XML", "OKRUH32.XML"}


def test_a_page_is_read_when_one_of_its_blocks_shows():
    always = pages.Block("A1.XML", ())
    curve = pages.Block("A2.XML", (("TO-KONSTANTNI", "0"), ("TO-NATOP-REZIM", "0")))
    spot = pages.Block("A3.XML", (("SPOTOVECENY-DSMODE", "2"),))
    blocks = [always, curve, spot]
    assert pages.pages_to_read(blocks, {}) == ["A1.XML"]  # unknown value: hidden
    values = {"TO-KONSTANTNI": "0", "TO-NATOP-REZIM": "0", "SPOTOVECENY-DSMODE": "1"}
    assert pages.pages_to_read(blocks, values) == ["A1.XML", "A2.XML"]
    values["TO-NATOP-REZIM"] = "1"  # every condition of a block must hold
    assert pages.pages_to_read(blocks, values) == ["A1.XML"]


def test_a_block_on_a_value_nobody_has_read_is_probed():
    own = pages.Block("AKU1.XML", (("VARIANTAAKUMULACE", "1"),))
    two = pages.Block("FVE2.XML", (("MZ-POVOLENI", "1"), ("FVE-ENABLED", "1")))
    assert pages.pages_to_probe([own, two], {}) == ["AKU1.XML", "FVE2.XML"]
    # A known condition that fails settles it: no read for the unknown one.
    assert pages.pages_to_probe([own, two], {"FVE-ENABLED": "0"}) == ["AKU1.XML"]
    assert pages.pages_to_probe([own], {"VARIANTAAKUMULACE": "0"}) == []
