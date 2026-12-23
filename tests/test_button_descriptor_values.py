"""A button press must send the value its descriptor element declares."""

import pytest

pytest.importorskip("homeassistant")

from custom_components.xcc.descriptor_parser import XCCDescriptorParser
from tests.pipeline import SAMPLE_DIR, build_pipeline
from tests.sample_io import read_sample_xml


@pytest.fixture(scope="module")
def pipeline():
    return build_pipeline()


def _parse(descriptor):
    parser = XCCDescriptorParser(ignore_visibility=True)
    xml = read_sample_xml(SAMPLE_DIR / descriptor)
    return parser.parse_descriptor_files({descriptor: xml})


@pytest.mark.parametrize(
    ("descriptor", "prop", "value"),
    [
        ("tuv1.xml", "MAIN-PRIORIZATORSPOTREBY-PRITUV-SANITACE", "1"),
        ("okruh.xml", "TO-NATOP-RESTART", "1"),
        ("nast.xml", "FLASH-STATE", "3"),
    ],
)
def test_button_value_is_recorded(descriptor, prop, value):
    assert _parse(descriptor)[prop].get("value") == value


def test_name_and_value_come_from_the_same_element():
    """Two buttons (Stop = 0, Run = 1) share the prop; the last one wins both."""
    config = _parse("tuv1.xml")["MAIN-PRIORIZATORSPOTREBY-PRITUV-SANITACE"]
    assert config["friendly_name_en"].endswith("Run")
    assert config.get("value") == "1"


def test_flash_readwrite_is_never_a_button(pipeline):
    """Nine save/load/delete-backup buttons share this one prop."""
    configs, processed, _ = pipeline
    assert configs["FLASH-READWRITE"]["entity_type"] == "sensor"
    assert configs["FLASH-READWRITE"]["writable"] is False
    buttons = [entry["prop"] for entry in processed["buttons"].values()]
    assert "FLASH-READWRITE" not in buttons
