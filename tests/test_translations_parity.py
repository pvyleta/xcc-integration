"""strings.json, en.json and cs.json must describe the same, current UI."""

import json
import re
from pathlib import Path

import pytest

XCC_DIR = Path(__file__).parent.parent / "custom_components" / "xcc"
FILES = ("strings.json", "translations/en.json", "translations/cs.json")

# Keep in step with the schemas in config_flow.py.
USER_FIELDS = {
    "ip_address",
    "username",
    "password",
    "scan_interval",
    "language",
    "regenerate_entity_ids",
}
OPTION_FIELDS = {"scan_interval", "regenerate_entity_ids"}
# Keep in step with translation_placeholders in coordinator.py.
ISSUE_PLACEHOLDERS = {"ip", "polls", "missing"}


def _load(name):
    return json.loads((XCC_DIR / name).read_text(encoding="utf-8"))


def _keys(node, prefix=""):
    if not isinstance(node, dict):
        return {prefix}
    return set().union(*(_keys(v, f"{prefix}.{k}") for k, v in node.items()))


def test_english_translation_exists():
    assert (XCC_DIR / "translations" / "en.json").is_file()


@pytest.mark.parametrize("name", FILES[1:])
def test_same_keys_as_strings_json(name):
    expected, actual = _keys(_load("strings.json")), _keys(_load(name))
    assert not expected - actual, "missing keys"
    assert not actual - expected, "extra keys"


@pytest.mark.parametrize("name", FILES)
def test_every_form_field_is_labelled(name):
    strings = _load(name)
    assert USER_FIELDS <= set(strings["config"]["step"]["user"]["data"])
    assert OPTION_FIELDS <= set(strings["options"]["step"]["init"]["data"])


@pytest.mark.parametrize("name", FILES)
def test_removed_entity_type_option_is_gone(name):
    user_step = _load(name)["config"]["step"]["user"]
    assert "entity_type" not in user_step["data"]
    assert "entity_type" not in user_step.get("data_description", {})


@pytest.mark.parametrize("name", FILES)
def test_data_gathering_issue(name):
    issue = _load(name)["issues"]["data_gathering_degraded"]
    assert issue["title"]
    assert issue["description"]
    assert set(re.findall(r"{(\w+)}", issue["description"])) <= ISSUE_PLACEHOLDERS
