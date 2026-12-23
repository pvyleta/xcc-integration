"""Pure helpers for resolving an HA entity_id back to an XCC property write.

The coordinator's ``async_set_entity_value`` method needs to translate an HA
entity_id (e.g. ``number.xcc_to_pozadovana_teplota``) back into the original
XCC ``prop`` (e.g. ``TO-POZADOVANA-TEPLOTA``) plus the optional ``internal_name``
that SYSCONFIG entities carry for the controller's internal addressing.

The live ``data`` dict of the most recent poll is the source of truth: it holds
the register ``NAME`` and the data page each value was read from, and a write
goes back to exactly that register on that page. The later steps (descriptor
table, uppercased entity_id) only name a prop; the client then has to guess
its page.

This module is import-safe without Home Assistant — it operates on plain dicts
and strings only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# Per-platform entity_id prefixes that ``resolve_property`` strips when falling
# back to deriving the prop from the entity_id. Order doesn't matter; each is
# applied with ``str.replace`` so a missing prefix is a no-op.
_PLATFORM_PREFIXES: tuple[str, ...] = (
    "number.xcc_",
    "switch.xcc_",
    "select.xcc_",
    "number.",
    "switch.",
    "select.",
)


@dataclass
class PropResolution:
    """Result of resolving an entity_id back to an XCC property.

    ``prop`` is empty if no resolution method produced anything (caller should
    treat that as failure). ``method`` describes the winning step for logging.
    """

    prop: str = ""
    internal_name: str | None = None
    page: str | None = None
    method: str = ""
    attempted: list[str] = field(default_factory=list)


def resolve_property(
    entity_id: str,
    data: dict[str, Any] | None,
    entity_configs: dict[str, Any] | None,
) -> PropResolution:
    """Resolve an HA entity_id to an XCC ``prop`` (and ``internal_name``).

    Parameters
    ----------
    entity_id:
        The HA entity_id whose value the caller wants to write to the XCC
        controller.
    data:
        The coordinator's most recent ``processed_data`` dict (the value
        ``DataUpdateCoordinator.data`` exposes after a successful update).
        May be ``None`` before the first poll completes.
    entity_configs:
        The ``self.entity_configs`` dict produced from descriptor parsing plus
        ``DESCRIPTOR_OVERRIDES``. May be ``None``/empty before descriptors are
        loaded.

    Returns
    -------
    A :class:`PropResolution` whose ``prop`` is empty when no method matched.
    """
    result = PropResolution()
    data = data or {}
    entity_configs = entity_configs or {}

    # Method 1 — the live per-type buckets: prop, register NAME and page all
    # come from the poll that produced the entity HA is now writing to.
    for bucket in ("numbers", "switches", "selects", "buttons"):
        entity_data = data.get(bucket, {}).get(entity_id)
        if not entity_data:
            continue
        attrs = entity_data.get("attributes") or {}
        prop = entity_data.get("prop") or attrs.get("field_name")
        if prop:
            result.prop = prop
            result.internal_name = attrs.get("internal_name") or None
            result.page = entity_data.get("page") or attrs.get("page") or None
            result.method = f"found in {bucket} data"
            result.attempted.append(result.method)
            return result

    # Method 2 — flat ``entities`` list (older code path; some entities only
    # exist there, never in the per-type buckets).
    for entity in data.get("entities", []) or []:
        if entity.get("entity_id") == entity_id:
            prop = (entity.get("prop") or "").upper()
            if prop:
                result.prop = prop
                result.internal_name = (entity.get("attributes") or {}).get("internal_name")
                result.page = entity.get("page") or None
                result.method = "found in general entities list"
                result.attempted.append(result.method)
                return result

    # Method 3 — descriptor configs keyed by canonical XCC prop.
    suffix = entity_id
    for prefix in _PLATFORM_PREFIXES:
        suffix = suffix.replace(prefix, "")
    suffix_upper = suffix.upper()
    for config_prop in entity_configs:
        if config_prop.lower() == suffix_upper.lower():
            result.prop = config_prop
            result.method = "found in entity configs"
            result.attempted.append(result.method)
            return result

    # Method 4 — last-resort uppercase derivation from the entity_id itself.
    # We always succeed here (just maybe with a wrong prop) so the caller can
    # log a single clear failure when the controller rejects the write.
    derived = entity_id
    for prefix in _PLATFORM_PREFIXES:
        derived = derived.replace(prefix, "")
    derived = derived.upper()
    if derived:
        result.prop = derived
        result.method = "derived from entity_id"
        result.attempted.append(result.method)
    return result
