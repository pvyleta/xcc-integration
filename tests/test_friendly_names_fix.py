"""Test friendly name fixes for XCC integration."""

import os
import pytest

pytest.importorskip("homeassistant")

from custom_components.xcc.descriptor_parser import XCCDescriptorParser
from tests.sample_io import read_sample_xml


@pytest.mark.parametrize(
    ("descriptor", "prop", "expected"),
    [
        (
            "okruh.xml",
            "TO-PR-PRETOPENI-POVOLENI",
            "Overheat circuit when the outside temp. decreases",
        ),
        # Empty text_en falls back to Czech.
        (
            "fve.xml",
            "FVE-CHARGEATCHEAPMAXSOC",
            "Ukončit nabíjení při překročení SOC baterie",
        ),
        (
            "fve.xml",
            "FVM0-CURRENTBATTERYSETTINGS-CHARGEIMAX",
            "Iverter 1 - Actual maximal charge current",
        ),
    ],
)
def test_friendly_name_fixes(sample_data_dir, descriptor, prop, expected):
    """English names come from the element or its row."""
    xml = read_sample_xml(os.path.join(sample_data_dir, descriptor))
    configs = XCCDescriptorParser()._parse_single_descriptor(
        xml, descriptor.rsplit(".", 1)[0]
    )
    assert configs[prop]["friendly_name_en"] == expected
