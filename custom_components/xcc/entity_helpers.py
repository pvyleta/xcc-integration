"""Pure helper functions for XCC entity-name normalization and type inference.

These helpers were extracted from ``coordinator.py`` so they can be reused by
platform modules (``sensor.py``, etc.) without dragging in a coordinator
instance, and so they can be unit-tested in isolation without importing
Home Assistant.

Nothing in this module imports from ``homeassistant`` or from the integration's
runtime classes — keep it that way so the test suite can exercise it in any
environment.
"""

from __future__ import annotations

import re
from typing import Any

# Property-name prefixes that descriptor and data pages disagree on. Stripping
# them lets ``normalize_property_name`` match e.g. ``WEB-OKRUHYODKAZPOCASI``
# against ``OKRUHYODKAZPOCASI`` from a different page.
_NORMALIZE_PREFIX_STRIPS: tuple[str, ...] = ("WEB-", "MAIN-", "CONFIG-")

_INVALID_ENTITY_ID_CHARS = re.compile(r"[^a-z0-9_]")
_REPEATED_UNDERSCORES = re.compile(r"_+")

# Heating-circuit namespacing. Mirrors xcc_client.qualify_circuit_prop, kept
# local so this module stays dependency-free (see module docstring).
_OKRUH_PROP_RE = re.compile(r"^OKRUH(\d+)-(.+)$")
# Room-zone namespacing, mirroring xcc_client.qualify_zone_prop.
_MZONA_PROP_RE = re.compile(r"^MZONA(\d+)-(.+)$")


def _circuit_base_props(prop: str) -> tuple[str, ...]:
    """Return the page-level names a namespaced prop may stand for.

    ``OKRUH<n>-X`` was either ``TO-X`` or ``X`` on its page; ``TO-X`` first.
    ``MZONA<n>-X`` was ``MULTIZONOVEOVLADANI-ZONA-X`` or ``X``, and
    ``MZONA<n>-STATS-X`` was ``MULTIZONOVEOVLADANISTATS-ZONA-X``.
    Empty when ``prop`` is not namespaced.
    """
    upper = (prop or "").upper()
    match = _OKRUH_PROP_RE.match(upper)
    if match:
        return f"TO-{match.group(2)}", match.group(2)
    match = _MZONA_PROP_RE.match(upper)
    if match:
        rest = match.group(2)
        bases = [f"MULTIZONOVEOVLADANI-ZONA-{rest}", rest]
        if rest.startswith("STATS-"):
            bases.insert(0, f"MULTIZONOVEOVLADANISTATS-ZONA-{rest[6:]}")
        return tuple(bases)
    return ()


def _in_table(prop: str, table: dict[str, Any]) -> bool:
    """Exact key match, counting a namespaced prop's bare counterpart.

    okruh.xml is shared across circuits, so ``OKRUH<n>-X`` is described (and
    pinned) wherever its circuit-0 twin is.
    """
    return prop in table or any(base in table for base in _circuit_base_props(prop))


def circuit_of_prop(prop: str) -> int | None:
    """Return the circuit index a namespaced prop belongs to, else None."""
    match = _OKRUH_PROP_RE.match((prop or "").upper())
    return int(match.group(1)) if match else None


def zone_of_prop(prop: str) -> int | None:
    """Return the room-zone index a namespaced prop belongs to, else None."""
    match = _MZONA_PROP_RE.match((prop or "").upper())
    return int(match.group(1)) if match else None


def _page_name_key(prop: str) -> str | None:
    """Namespace (``OKRUH<n>`` / ``MZONA<n>``) whose PAGENAME labels ``prop``."""
    circuit = circuit_of_prop(prop)
    if circuit is not None:
        return f"OKRUH{circuit}"
    zone = zone_of_prop(prop)
    return f"MZONA{zone}" if zone is not None else None


def own_or_twin_config(prop: str, table: dict[str, Any]) -> dict[str, Any]:
    """Exact descriptor entry for ``prop``, else its circuit-0 twin's, else ``{}``."""
    for key in (prop, *_circuit_base_props(prop)):
        if key in table:
            return table[key]
    return {}


def circuit_label(circuit: int, page_name: str | None = None) -> str:
    """The controller's name for a circuit: its ``PAGENAME``, else the default.

    main.xml numbers ``okruh.xml?page=n`` as ``n + 1`` and names unrenamed
    circuits ``Okruh <n + 1>``, so the page index alone would be off by one.
    """
    return (page_name or "").strip() or f"Okruh {circuit + 1}"


def circuit_page_name(entities: dict[str, dict[str, Any]], prop: str) -> str | None:
    """Live ``PAGENAME`` of the circuit ``prop`` belongs to, from entity metadata."""
    key = _page_name_key(prop)
    if key is None:
        return None
    meta = entities.get(f"xcc_{key.lower()}_pagename") or {}
    return (meta.get("data") or {}).get("state")


def qualify_circuit_name(name: str, prop: str, page_name: str | None = None) -> str:
    """Prefix a secondary circuit's entity name with its circuit's label.

    Secondary circuits inherit circuit 0's descriptor, so without this every
    circuit renders under the same name. Circuit 0 and non-circuit props are
    returned unchanged. A name that is just the namespaced prop falls back to
    the bare prop, matching how circuit 0's undescribed twin is named.
    """
    circuit = circuit_of_prop(prop)
    zone = zone_of_prop(prop)
    if circuit is None and zone is None:
        return name
    if not name or name.upper() == prop.upper():
        name = prop.split("-", 1)[1]
    if zone is not None:
        # Every zone is labelled, zone 0 included: none has a bare twin.
        return f"{(page_name or '').strip() or f'Zone {zone + 1}'} {name}"
    return f"{circuit_label(circuit, page_name)} {name}"


# Room-zone thermostat (climate.py): suffixes of the zone entities it is built
# from, as in ``xcc_mzona<n>_<suffix>``.
ZONE_TARGET = "pozadovana"
ZONE_CURRENT = "stats_teplota"
ZONE_SWITCH = "povoleni"
ZONE_MODE = "rezim"
ZONE_VALVE = "stats_output"
ZONE_COOLING = "config_chlazeni"
ZONE_CONTROL = "config_rizeni"
_ZONE_TARGET_KEY_RE = re.compile(rf"^xcc_mzona(\d+)_{ZONE_TARGET}$")
_VALUE_BUCKETS = ("numbers", "sensors", "switches", "selects", "binary_sensors")


def zone_climate_key(zone: int) -> str:
    """Key of a zone's thermostat, and the prefix of the zone's entity keys."""
    return f"xcc_mzona{zone}"


def zone_value(data: dict[str, Any] | None, zone: int, suffix: str) -> str | None:
    """Polled value of one zone entity, whatever platform it landed on."""
    key = f"{zone_climate_key(zone)}_{suffix}"
    for bucket in _VALUE_BUCKETS:
        record = ((data or {}).get(bucket) or {}).get(key)
        if record is not None:
            return record.get("state")
    return None


def zone_climates(data: dict[str, Any] | None) -> list[int]:
    """Zones a thermostat can stand for, from one poll's processed data.

    A zone needs its requested and actual room temperature, and has to be
    controlled by room temperature: the controller's page shows both rows only
    while ``CONFIG-RIZENI`` is 0.
    """
    zones = []
    for key in (data or {}).get("numbers") or {}:
        match = _ZONE_TARGET_KEY_RE.match(key)
        if not match:
            continue
        zone = int(match.group(1))
        if zone_value(data, zone, ZONE_CURRENT) is None:
            continue
        control = zone_value(data, zone, ZONE_CONTROL)
        try:
            by_room_temperature = control is None or float(control) == 0
        except ValueError:
            by_room_temperature = False
        if by_room_temperature:
            zones.append(zone)
    return sorted(zones)


def zone_label(entities: dict[str, dict[str, Any]], zone: int) -> str:
    """The zone's own name on the controller, else ``Zone <n + 1>``."""
    name = circuit_page_name(entities, f"MZONA{zone}-{ZONE_TARGET.upper()}")
    return (name or "").strip() or f"Zone {zone + 1}"


def select_option_labels(
    options: list[dict[str, Any]], language: str
) -> list[tuple[str, str]]:
    """``(label, controller value)`` per select option, in ``language``.

    English prefers ``text_en``, Czech ``text``; each falls back to the other
    and then to the raw value.
    """
    first, second = ("text_en", "text") if language == "english" else ("text", "text_en")
    labels = [
        (
            opt.get(first) or opt.get(second) or opt.get("value", ""),
            opt.get("value", ""),
        )
        for opt in options
    ]
    # HA needs distinct options; two values sharing a label get the value added.
    texts = [label for label, _ in labels]
    return [
        (f"{label} ({value})" if texts.count(label) > 1 else label, value)
        for label, value in labels
    ]


_REAL_DECIMALS_RE = re.compile(r"_REAL_\.(\d)f$")


def number_step(configured_step: float | None, internal_name: str | None) -> float:
    """Increment for a number entity.

    A descriptor step wins. Descriptors rarely carry one, so otherwise the
    register's own format decides: ``__R60812_REAL_.1f`` holds one decimal,
    hence 0.1. Anything else steps by 1.
    """
    if configured_step is not None:
        return configured_step
    match = _REAL_DECIMALS_RE.search(internal_name or "")
    return 10 ** -int(match.group(1)) if match else 1.0


def is_undocumented_switch(meta: dict[str, Any] | None) -> bool:
    """True for a switch the controller's own pages do not offer as a setting.

    A ``_BOOL_i`` register without a descriptor becomes a writable switch
    (installer variants ``VARIANTA*``, page visibility ``WEB-MZO-VIDITELNOST*``,
    status bits such as ``SZAPNUTO``). Nothing says what writing it does, so
    such a switch exists but is disabled until the user enables it. An entry in
    ``DESCRIPTOR_OVERRIDES`` (``HIDDEN_SWITCHES``) is a descriptor.
    """
    if not meta or meta.get("type") != "switch":
        return False
    descriptor = meta.get("descriptor_config") or {}
    return (
        not descriptor
        or descriptor.get("source") == "NAST"
        or meta.get("device") == "XCC_HIDDEN_SETTINGS"
    )


def register_scale(config: dict[str, Any] | None) -> float:
    """Register units per displayed unit, from the descriptor's ``multi``.

    ``<number multi="3" unit="kW">`` over a register holding ``2500.0`` is
    2.5 kW on the controller's own page: the register is in W. A value is
    divided by this on the way in and multiplied on the way out.
    """
    multi = (config or {}).get("multi") or 0
    return float(10 ** multi) if isinstance(multi, int) and multi > 0 else 1.0


_NUMERIC_REGISTER_RE = re.compile(r"_(?:L?REAL|U?[SD]?INT)_")
_TEXT_DATA_TYPES = frozenset({"time", "date", "datetime", "string", "bool"})


def is_numeric_register(
    internal_name: str | None, descriptor_data_type: str | None = None
) -> bool:
    """True when a read-only value is a number worth recording statistics for.

    The register NAME carries its type (``__R60812_REAL_.1f``, ``_USINT_u``);
    strings, datetimes and flags are ``_STRING``, ``_DT_`` and ``_BOOL_``. A
    descriptor that shows the value as a time, a date or a flag wins over a
    numeric register.
    """
    if (descriptor_data_type or "").lower() in _TEXT_DATA_TYPES:
        return False
    return bool(_NUMERIC_REGISTER_RE.search(internal_name or ""))


_TIME_REGISTER_RE = re.compile(r"_TIME_Thh:mm$")


def is_time_register(internal_name: str | None) -> bool:
    """True for a register the controller reads and writes as ``hh:mm``."""
    return bool(_TIME_REGISTER_RE.search(internal_name or ""))


def parse_register_time(value: Any) -> tuple[int, int] | None:
    """``"22:30"`` as ``(22, 30)``; None for anything that is no time of day.

    A duration register can hold ``24:00`` or more, which no clock shows.
    """
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", str(value or "").strip())
    if not match:
        return None
    hours, minutes = int(match.group(1)), int(match.group(2))
    return (hours, minutes) if hours < 24 and minutes < 60 else None


def format_entity_id_suffix(prop: str) -> str:
    """Format an XCC property name into a valid Home Assistant entity-ID suffix.

    The ``xcc_`` prefix is **not** added — callers prepend it themselves so the
    same helper can be used for entity_id lookups that already include it.

    Examples
    --------
    >>> format_entity_id_suffix("TOPNEOKRUHYIN3-FVEPRETOPENI-PRIORITA")
    'topneokruhyin3_fvepretopeni_priorita'
    >>> format_entity_id_suffix("FVE.ENABLED")
    'fve_enabled'
    >>> format_entity_id_suffix("")
    'unknown'
    """
    entity_id = prop.lower().replace("-", "_").replace(".", "_").replace(" ", "_")
    entity_id = _INVALID_ENTITY_ID_CHARS.sub("_", entity_id)
    entity_id = _REPEATED_UNDERSCORES.sub("_", entity_id).strip("_")
    return entity_id or "unknown"


def normalize_property_name(prop: str) -> str:
    """Normalize an XCC property name for cross-page lookup.

    Different XCC pages occasionally refer to the same logical property using
    slightly different separators (``_`` vs ``-`` vs ``.``) or page-scoped
    prefixes (``WEB-``, ``MAIN-``, ``CONFIG-``). This helper produces a
    canonical form so the coordinator can match a data-page prop against a
    descriptor prop even when those cosmetics differ.
    """
    normalized = prop.upper().replace("_", "-").replace(".", "-")
    for prefix in _NORMALIZE_PREFIX_STRIPS:
        if normalized.startswith(prefix):
            normalized = normalized[len(prefix):]
            break
    return normalized


def infer_entity_type_from_attributes(entity: dict[str, Any]) -> str:
    """Infer a Home Assistant entity type from raw XCC entity attributes.

    Used when no descriptor entry exists for a property; relies purely on the
    register suffix (``_BOOL_i`` → boolean, ``_REAL_`` → numeric, etc.) that
    ``parse_xml_entities`` records under ``data_type``/``element_type``/
    ``is_settable``.

    Returns a *plural* key matching the buckets in
    ``XCCDataUpdateCoordinator._process_entities``'s ``processed_data`` dict.
    """
    attributes = entity.get("attributes", {})
    data_type = attributes.get("data_type", "unknown")
    element_type = attributes.get("element_type", "unknown")
    is_settable = attributes.get("is_settable", False)

    if data_type == "boolean":
        return "switches" if is_settable else "binary_sensors"
    if data_type == "enum":
        return "selects" if is_settable else "sensors"
    if data_type == "numeric":
        return "numbers" if is_settable else "sensors"
    if element_type in ("INPUT", "SELECT"):
        return "selects"
    return "sensors"


def lookup_with_normalized_fallback(
    prop: str,
    table: dict[str, Any],
    default: Any = None,
) -> Any:
    """Look up ``prop`` in ``table``, falling back to a normalized match.

    First tries an exact key match (the common case), then falls back to
    matching ``normalize_property_name(prop)`` against normalized table keys.
    Returns ``default`` when nothing matches.

    This is the shared lookup logic that previously appeared inline in
    ``XCCDataUpdateCoordinator.get_entity_type``, ``is_writable``, and
    ``get_entity_config``.
    """
    config = table.get(prop)
    if config is not None:
        return config

    normalized_prop = normalize_property_name(prop)
    for key, value in table.items():
        if normalize_property_name(key) == normalized_prop:
            return value

    # Circuit-namespaced props (OKRUH<n>-KONSTANTA) have no descriptor of their
    # own — okruh.xml is byte-identical for every ?page=N and describes them
    # under the bare name. Fall back to that so secondary circuits inherit
    # circuit 0's entity type, unit, select options and read-only pins.
    missing = object()
    for base_prop in _circuit_base_props(prop):
        config = lookup_with_normalized_fallback(base_prop, table, missing)
        if config is not missing:
            return config

    return default


# Device priority order used by ``process_entities``. Highest priority first.
# Any entity whose page-derived device key (see ``_normalize_page_to_device``)
# is *not* listed here is silently dropped, so every sub-device whose data
# pages may carry descriptor-backed props must appear in this tuple.
# Keep in sync with ``XCCDataUpdateCoordinator._init_device_info``.
_DEVICE_PRIORITY: tuple[str, ...] = (
    "CONTROLLER",  # const.MAIN_DEVICE: props a descriptor pins to the controller
    "SPOT",
    "FVEINV",
    "FVE",
    "BIV",
    "BIVTUV",
    "OKRUH",
    "MZONA",
    "TUV1",
    "TUV2",
    "BAZEN1",
    "BAZEN2",
    "BAZMIST",
    "SOLAR",
    "AKU",
    "POCASI",
    "STAVJED",
    "NAST",
    "XCC_HIDDEN_SETTINGS",
)

# Entity-type → processed_data bucket. Anything not in this map falls through
# to the ``sensors`` bucket.
_BUCKET_BY_TYPE: dict[str, str] = {
    "switch": "switches",
    "binary_sensor": "binary_sensors",
    "number": "numbers",
    "select": "selects",
    "button": "buttons",
    "time": "times",
}


def _resolve_friendly_name(
    config: dict[str, Any],
    prop: str,
    language: str,
    page_names: dict[str | None, str] | None = None,
) -> str:
    """Return the preferred friendly name for the given descriptor config.

    Mirrors ``XCCDataUpdateCoordinator._get_friendly_name`` but without a
    coordinator instance; ``language`` is matched against ``"english"`` so
    the helper doesn't have to import ``const``.
    """
    if language == "english":
        name = (
            config.get("friendly_name_en")
            or config.get("friendly_name")
            or prop
        )
    else:
        name = (
            config.get("friendly_name")
            or config.get("friendly_name_en")
            or prop
        )

    return qualify_circuit_name(name, prop, (page_names or {}).get(_page_name_key(prop)))


_KNOWN_DEVICES: tuple[str, ...] = (
    "FVEINV", "FVE", "BIVTUV", "BIV", "OKRUH", "MZONA", "TUV1", "TUV2",
    "BAZEN1", "BAZEN2", "BAZMIST", "SOLAR", "AKU", "POCASI", "STAVJED",
    "NAST", "SPOT",
)


def device_key_of_page(data_page: str) -> str:
    """Device a data page's entities belong to.

    ``TUV12.XML`` is the hot water tank ``TUV1``, ``OKRUH22.XML`` the heating
    circuits ``OKRUH``. A page of no known device is its own device, named by
    its page without the block number: ``VZT1.XML`` is ``VZT``.
    """
    stem = data_page.upper().removesuffix(".XML")
    if stem == "STATUS":
        return "STAVJED"
    if stem.startswith("FVESOC"):
        return "FVE"
    for device in _KNOWN_DEVICES:  # longer names first where one prefixes another
        if stem.startswith(device):
            return device
    return stem.rstrip("0123456789") or stem


def _normalize_page_to_device(page: str, prop: str = "") -> str:
    """Map a data page onto the device its entities belong to."""
    return device_key_of_page(page)


def process_entities(
    raw_entities: list[dict[str, Any]],
    entity_configs: dict[str, dict[str, Any]],
    language: str,
) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """Transform raw XCC entities into Home Assistant platform buckets.

    Pure extraction of ``XCCDataUpdateCoordinator._process_entities`` so the
    pipeline can be exercised in unit tests without instantiating a
    coordinator (and therefore without a running Home Assistant).

    Parameters
    ----------
    raw_entities:
        List produced by ``xcc_client.parse_xml_entities``.
    entity_configs:
        Descriptor/override table keyed by XCC property name
        (``XCCDescriptorParser.parse_descriptor_files`` output, optionally
        merged with ``DESCRIPTOR_OVERRIDES``).
    language:
        Either ``"english"`` or ``"czech"`` — controls friendly-name
        preference.

    Returns
    -------
    (processed_data, entities_metadata)
        ``processed_data`` has the exact structure expected by the platform
        modules (``sensors``, ``binary_sensors``, ``switches``, ``numbers``,
        ``selects``, ``buttons``, ``climates``, ``entities``).
        ``entities_metadata`` is the dict that the coordinator stores on
        ``self.entities`` (keyed by ``xcc_<suffix>``).
    """
    processed_data: dict[str, Any] = {
        "sensors": {},
        "binary_sensors": {},
        "switches": {},
        "numbers": {},
        "selects": {},
        "buttons": {},
        "times": {},
        "climates": {},
    }
    entities_list: list[dict[str, Any]] = []
    entities_metadata: dict[str, dict[str, Any]] = {}

    entities_with_descriptors: list[dict[str, Any]] = []
    entities_without_descriptors: list[dict[str, Any]] = []
    page_names: dict[str | None, str] = {}

    for entity in raw_entities:
        prop = entity["attributes"]["field_name"]
        page = entity["attributes"].get("page", "unknown")
        has_descriptor = _in_table(prop, entity_configs)
        name_key = _page_name_key(prop)
        if name_key is not None and prop.upper() == f"{name_key}-PAGENAME":
            page_names[name_key] = entity.get("state") or ""
        is_nast_entity = page.upper().startswith("NAST")
        if has_descriptor or is_nast_entity:
            entities_with_descriptors.append(entity)
        else:
            entities_without_descriptors.append(entity)

    entities_by_page: dict[str, list[dict[str, Any]]] = {}
    for entity in entities_with_descriptors:
        prop = entity["attributes"]["field_name"]
        page = entity["attributes"].get("page", "unknown")
        # A descriptor may pin the device; otherwise the page decides.
        device_key = own_or_twin_config(prop, entity_configs).get(
            "device"
        ) or _normalize_page_to_device(page, prop)
        entities_by_page.setdefault(device_key, []).append(entity)

    if entities_without_descriptors:
        entities_by_page["XCC_HIDDEN_SETTINGS"] = entities_without_descriptors

    assigned_entities: set[str] = set()
    # A page of no known device is a device of its own, after the known ones.
    device_order = [
        *_DEVICE_PRIORITY[:-1],
        *sorted(set(entities_by_page) - set(_DEVICE_PRIORITY)),
        _DEVICE_PRIORITY[-1],
    ]
    for device_name in device_order:
        if device_name not in entities_by_page:
            continue
        for entity in entities_by_page[device_name]:
            prop = entity["attributes"]["field_name"]
            if prop in assigned_entities:
                continue
            assigned_entities.add(prop)

            config = lookup_with_normalized_fallback(prop, entity_configs)
            entity_type = (config or {}).get("entity_type", "sensor")
            if entity_type == "sensor" and not _in_table(prop, entity_configs):
                parsed_type = entity.get("entity_type")
                if parsed_type and parsed_type != "sensor":
                    entity_type = parsed_type

            if entity_type == "time" and not is_time_register(
                entity["attributes"].get("internal_name")
            ):
                # The descriptor shows hh:mm, the register holds something
                # else: readable, but not settable as a time of day.
                entity_type = "sensor"

            descriptor_config = own_or_twin_config(prop, entity_configs)
            if (
                entity["attributes"].get("page", "").upper().startswith("NAST")
                and not descriptor_config
            ):
                entity_attrs = entity.get("attributes", {})
                descriptor_config = {
                    "friendly_name": entity_attrs.get(
                        "friendly_name", prop.replace("-", " ").title()
                    ),
                    "friendly_name_en": entity_attrs.get(
                        "friendly_name", prop.replace("-", " ").title()
                    ),
                    "unit": entity_attrs.get("unit_of_measurement", ""),
                    "element_type": entity.get("entity_type", "sensor"),
                    "source": "NAST",
                }

            friendly_name = _resolve_friendly_name(
                descriptor_config, prop, language, page_names
            )
            unit = (
                descriptor_config.get("unit")
                or entity["attributes"].get("unit", "")
            )
            entity_id = f"xcc_{format_entity_id_suffix(prop)}"
            page = entity["attributes"].get("page", "unknown")

            entities_list.append({
                "entity_id": entity_id,
                "prop": prop,
                "name": friendly_name,
                "friendly_name": friendly_name,
                "state": entity["attributes"].get("value", ""),
                "unit": unit,
                "page": page,
                "device": device_name,
            })

            entities_metadata[entity_id] = {
                "type": entity_type,
                "entity_id": entity_id,
                "data": entity,
                "page": page,
                "prop": prop,
                "descriptor_config": descriptor_config,
                "device": device_name,
            }

            state_data = {
                "state": entity.get("state", ""),
                "attributes": entity["attributes"],
                "entity_id": entity_id,
                "prop": prop,
                "name": friendly_name,
                "unit": unit,
                "page": page,
                "device": device_name,
            }
            bucket = _BUCKET_BY_TYPE.get(entity_type, "sensors")
            processed_data[bucket][entity_id] = state_data

            if entity_type != "button":
                continue
            # The other buttons on this register (see descriptor_parser): same
            # prop, page and register, their own value, name and entity.
            base_entity = entities_list[-1]
            used_names = {base_entity.get("name")}
            for other in descriptor_config.get("other_buttons") or ():
                value = str(other["value"])
                slug = format_entity_id_suffix(value.replace("-", "minus_"))
                other_id = f"{entity_id}_{slug}"
                other_config = {
                    **descriptor_config,
                    **{k: v for k, v in other.items() if v is not None},
                    "other_buttons": None,
                }
                other_name = _resolve_friendly_name(
                    other_config, prop, language, page_names
                )
                if other_name in used_names:
                    # "Up" eight times over: the value tells them apart.
                    other_name = f"{other_name} {value}"
                used_names.add(other_name)
                entities_list.append(
                    {**base_entity, "entity_id": other_id, "name": other_name,
                     "friendly_name": other_name}
                )
                entities_metadata[other_id] = {
                    **entities_metadata[entity_id],
                    "entity_id": other_id,
                    "descriptor_config": other_config,
                }
                processed_data[bucket][other_id] = {
                    **state_data, "entity_id": other_id, "name": other_name,
                }

    processed_data["entities"] = entities_list
    return processed_data, entities_metadata


# ---------------------------------------------------------------------------
# Data-gathering health
#
# A flaky controller can keep dropping some data pages while the overall poll
# still "succeeds": ``client.fetch_pages`` returns an ``"Error: ..."`` string for
# each page it could not fetch, and the coordinator simply skips those. Their
# entities then go stale/unavailable silently. These pure helpers let the
# coordinator fold each poll into two streak counters so a diagnostic
# binary_sensor + a Repairs issue can alert once the gap persists.
# ---------------------------------------------------------------------------

def in_latest_poll(data: dict[str, Any] | None, entity_key: str) -> bool:
    """True when the last poll read a value for ``entity_key`` (``xcc_*``).

    A poll holds only the pages it read: a block the controller hides, or a
    page that timed out, leaves its entities without a value.
    """
    return any(
        isinstance(bucket, dict) and entity_key in bucket
        for bucket in (data or {}).values()
    )


def configured_scan_interval(
    data: dict[str, Any], options: dict[str, Any], default: int
) -> int:
    """Polling interval in seconds: Configure (options) wins over initial setup."""
    return options.get("scan_interval", data.get("scan_interval", default))


def configured_language(
    data: dict[str, Any], options: dict[str, Any], default: str
) -> str:
    """Language of names and select options: Configure wins over initial setup."""
    return options.get("language") or data.get("language") or default


def missing_data_pages(
    expected_pages: "list[str] | set[str]", pages_data: dict[str, Any] | None
) -> list[str]:
    """Return the expected data pages NOT successfully gathered this poll.

    A page counts as gathered only when ``pages_data`` holds it with real content
    (not an ``"Error: ..."`` sentinel). A requested page absent from
    ``pages_data`` also counts as missing.
    """
    gathered = {
        page
        for page, content in (pages_data or {}).items()
        if isinstance(content, str) and not content.startswith("Error:")
    }
    return sorted(set(expected_pages) - gathered)


def next_gather_health(
    missing_pages: list[str],
    poll_failed: bool,
    prev_incomplete: int,
    prev_failed: int,
) -> tuple[int, int]:
    """Fold one poll's outcome into ``(incomplete_streak, failed_streak)``.

    - A *failed* poll (the whole update raised) bumps the failed streak and
      leaves the incomplete streak untouched — completeness can't be judged.
    - A *successful* poll clears the failed streak, then bumps the incomplete
      streak when any expected page is missing, else resets it to 0.
    """
    if poll_failed:
        return prev_incomplete, prev_failed + 1
    incomplete = prev_incomplete + 1 if missing_pages else 0
    return incomplete, 0
