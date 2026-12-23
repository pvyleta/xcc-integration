"""Select option labels follow the configured language."""

import importlib.util
import os
import sys

import pytest

_XCC_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "custom_components", "xcc")
)
_spec = importlib.util.spec_from_file_location(
    "_xcc_entity_helpers_select", os.path.join(_XCC_DIR, "entity_helpers.py")
)
_entity_helpers = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = _entity_helpers
_spec.loader.exec_module(_entity_helpers)
select_option_labels = _entity_helpers.select_option_labels

OPTIONS = [
    {"value": "0", "text": "Tepelným čerpadlem", "text_en": "Heat pump"},
    {"value": "1", "text": "Externím ohřevem", "text_en": "External source"},
]


def test_english_uses_english_text():
    # The stored language value is "english"; comparing against "en" left
    # every English install on Czech options until 2.0.0.
    assert select_option_labels(OPTIONS, "english") == [
        ("Heat pump", "0"),
        ("External source", "1"),
    ]


def test_czech_uses_czech_text():
    assert select_option_labels(OPTIONS, "czech") == [
        ("Tepelným čerpadlem", "0"),
        ("Externím ohřevem", "1"),
    ]


@pytest.mark.parametrize("language", ["english", "czech"])
def test_missing_translation_falls_back(language):
    options = [{"value": "0", "text": "Vypnuto"}, {"value": "1", "text_en": "On"}, {"value": "2"}]
    assert select_option_labels(options, language) == [
        ("Vypnuto", "0"),
        ("On", "1"),
        ("2", "2"),
    ]


def test_duplicate_labels_stay_distinct():
    options = [{"value": "0", "text_en": "Auto"}, {"value": "3", "text_en": "Auto"}]
    assert select_option_labels(options, "english") == [("Auto (0)", "0"), ("Auto (3)", "3")]


def test_select_platform_uses_the_helper():
    source = open(os.path.join(_XCC_DIR, "select.py"), encoding="utf-8").read()
    assert "select_option_labels(" in source
    assert 'language == "en"' not in source
