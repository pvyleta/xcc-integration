"""Resolve an entity back to the controller register it was read from.

The controller is written by register, not by prop: a write is a POST of
``{register NAME: value}`` to the data page that publishes the register. Every
poll reads both for every value (``<INPUT P=... NAME=... VALUE=...>`` on a
known page), so the entity map built from the polls is the only source a write
needs. Nothing here guesses a page or a register from a prop name.

Import-safe without Home Assistant: plain dicts and strings only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_DOMAIN_PREFIXES: tuple[str, ...] = ("number.", "switch.", "select.", "button.")

# A register NAME ends in its PLC type and print format: ``__R69632_REAL_.1f``,
# ``__R69626_USINT_u``, ``__R44907.0_BOOL_i``, ``__R1_TIME_Thh:mm``.
_REGISTER_FORMAT_RE = re.compile(r"_(BOOL|U?[SD]?INT|L?REAL)_(.*)$")
_DECIMALS_RE = re.compile(r"\.(\d+)f")


@dataclass(frozen=True)
class WriteTarget:
    """Where a value goes: the register ``register`` on data page ``page``."""

    prop: str
    page: str
    register: str


def resolve_write_target(
    entity_id: str, entities: dict[str, dict[str, Any]] | None
) -> WriteTarget | None:
    """Return the register behind ``entity_id``, or ``None`` if none was read.

    ``entities`` is the coordinator's long-lived entity map (``xcc_<suffix>`` ->
    metadata with ``prop``, ``page`` and the raw poll entity under ``data``). It
    outlives a poll that missed a page, so a write still finds its register.
    """
    if not entities:
        return None
    key = entity_id
    for prefix in _DOMAIN_PREFIXES:
        if key.startswith(prefix):
            key = key[len(prefix):]
            break
    meta = entities.get(key)
    if not meta:
        return None
    attributes = (meta.get("data") or {}).get("attributes") or {}
    register = attributes.get("internal_name")
    page = meta.get("page") or attributes.get("page")
    prop = meta.get("prop") or attributes.get("field_name")
    if not (register and page and prop):
        return None
    return WriteTarget(prop=prop, page=page, register=register)


def format_register_value(register: str, value: Any) -> str:
    """Format ``value`` the way the register's own type and format state it.

    Home Assistant hands numbers over as floats; an integer register gets
    ``9``, not ``9.0``, and a ``REAL`` gets the decimals of its print format.
    A value that does not fit (text for a time register, a fraction for an
    integer one) is passed through for the controller to judge.
    """
    text = str(value)
    match = _REGISTER_FORMAT_RE.search(register or "")
    if not match:
        return text
    try:
        number = float(value)
    except (TypeError, ValueError):
        return text
    kind, print_format = match.groups()
    if kind.endswith("REAL"):
        decimals = _DECIMALS_RE.fullmatch(print_format)
        return f"{number:.{decimals.group(1)}f}" if decimals else text
    if number != int(number):
        return text
    return str(int(number))
