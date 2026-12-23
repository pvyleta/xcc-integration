"""Run tests/sample_data through the same pipeline the coordinator uses.

Import only after ``pytest.importorskip("homeassistant")``.
"""

from __future__ import annotations

from pathlib import Path

from custom_components.xcc.const import DESCRIPTOR_OVERRIDES, ENGLISH_NAME_OVERRIDES
from custom_components.xcc.descriptor_parser import XCCDescriptorParser
from custom_components.xcc.entity_helpers import process_entities
from custom_components.xcc.xcc_client import parse_xml_entities
from tests.sample_io import read_sample_xml

SAMPLE_DIR = Path(__file__).parent / "sample_data"
SKIP_DESCRIPTORS = {"main.xml", "main_mzo_capture.xml", "diag.xml"}
# SPOT1.XML is really a login page.
SKIP_DATA = {"LOGIN.XML", "DIAG1.XML", "SPOT1.XML"}


def _build():
    descriptors = {
        path.name: read_sample_xml(path)
        for path in sorted(SAMPLE_DIR.glob("*.xml"))
        if path.name not in SKIP_DESCRIPTORS
    }
    pages = {
        path.name: read_sample_xml(path)
        for path in sorted(SAMPLE_DIR.glob("*.XML"))
        if path.name not in SKIP_DATA
    }

    parser = XCCDescriptorParser(ignore_visibility=True)
    configs = parser.parse_descriptor_files(descriptors)
    configs.update(DESCRIPTOR_OVERRIDES)
    for prop, names in ENGLISH_NAME_OVERRIDES.items():
        if prop in configs:
            configs[prop] = {**configs[prop], **names}

    raw = []
    for name, xml in pages.items():
        raw.extend(parse_xml_entities(xml, name))
    processed, entity_map = process_entities(raw, configs, "english")
    return configs, processed, pages, entity_map


def build_pipeline():
    """Return ``(configs, processed, pages)``; ``pages`` maps data page to XML."""
    return _build()[:3]


def build_entity_map():
    """Return what the coordinator keeps as ``coordinator.entities``."""
    return _build()[3]
