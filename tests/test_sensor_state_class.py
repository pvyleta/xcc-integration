"""Which read-only values get a state class, decided by the register type."""

import pytest

pytest.importorskip("homeassistant")

from custom_components.xcc.entity_helpers import is_numeric_register


@pytest.mark.parametrize(
    "register",
    [
        "__R60812_REAL_.1f",
        "__R11876_REAL_.0f",
        "__R107082_USINT_u",
        "__R5000_INT_d",
        "__R5000_UINT_u",
        "__R5000_UDINT_u",
        "__R5000_DINT_d",
    ],
)
def test_number_registers_are_numeric(register):
    assert is_numeric_register(register)


@pytest.mark.parametrize(
    "register",
    ["__R44907.0_BOOL_i", "__R100_STRING[15]_s", "__R200_DT_", "", None],
)
def test_flags_text_and_unknown_registers_are_not(register):
    assert not is_numeric_register(register)


@pytest.mark.parametrize("data_type", ["time", "date", "datetime", "string", "bool"])
def test_descriptor_display_type_wins_over_a_numeric_register(data_type):
    assert not is_numeric_register("__R60812_REAL_.1f", data_type)


def test_real_descriptor_type_stays_numeric():
    assert is_numeric_register("__R60812_REAL_.1f", "real")
