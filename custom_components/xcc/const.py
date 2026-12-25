"""Constants for the XCC Heat Pump Controller integration."""

from __future__ import annotations

import json
import os
from typing import Final

# Integration domain
DOMAIN: Final = "xcc"


def get_version() -> str:
    """Get version from manifest.json."""
    try:
        manifest_path = os.path.join(os.path.dirname(__file__), "manifest.json")
        with open(manifest_path) as f:
            manifest = json.load(f)
            return manifest.get("version", "unknown")
    except Exception:
        return "unknown"


# Get version from manifest.json automatically
VERSION: Final = get_version()

# Configuration constants
CONF_IP_ADDRESS: Final = "ip_address"
CONF_USERNAME: Final = "username"
CONF_PASSWORD: Final = "password"
CONF_SCAN_INTERVAL: Final = "scan_interval"
CONF_ENTITY_TYPE: Final = "entity_type"
CONF_LANGUAGE: Final = "language"
CONF_REGENERATE_ENTITY_IDS: Final = "regenerate_entity_ids"
# Menu addresses (pages.py): pages read although the controller reports them
# unused, and pages not read although it reports them in use.
CONF_ENABLED_PAGES: Final = "enabled_pages"
CONF_DISABLED_PAGES: Final = "disabled_pages"
# One-shot: the page choice changed, remove the entities of pages not read.
CONF_CLEAN_UP_ENTITIES: Final = "clean_up_entities"

# Default values
DEFAULT_USERNAME: Final = "xcc"
DEFAULT_PASSWORD: Final = "xcc"
DEFAULT_SCAN_INTERVAL: Final = 120  # seconds (2 minutes)
DEFAULT_TIMEOUT: Final = 10  # seconds, per request
# Whole data-page batch of one poll. A healthy ~21-page poll takes ~7 s and up
# to ~3x that while HA is starting; stays under DEFAULT_SCAN_INTERVAL.
DEFAULT_POLL_TIMEOUT: Final = 60  # seconds
# Consecutive incomplete/failed polls before binary_sensor.xcc_data_incomplete
# (+ a Repairs issue) fires. 5 x 120 s default scan ~= 10 min of missing data.
DEFAULT_MISSING_PAGE_ALERT_POLLS: Final = 5

# Language options
LANGUAGE_ENGLISH: Final = "english"
LANGUAGE_CZECH: Final = "czech"
DEFAULT_LANGUAGE: Final = LANGUAGE_ENGLISH

# Visibility handling options
CONF_IGNORE_VISIBILITY: Final = "ignore_visibility_conditions"
DEFAULT_IGNORE_VISIBILITY: Final = False

# Entity type options
ENTITY_TYPE_INTEGRATION: Final = "integration"
DEFAULT_ENTITY_TYPE: Final = ENTITY_TYPE_INTEGRATION

# Device information
MANUFACTURER: Final = "XCC"
MODEL: Final = "Heat Pump Controller"

# Entity categories
ENTITY_CATEGORY_CONFIG: Final = "config"
ENTITY_CATEGORY_DIAGNOSTIC: Final = "diagnostic"


# Update intervals
UPDATE_INTERVAL_FAST: Final = 30  # seconds - for frequently changing values
UPDATE_INTERVAL_SLOW: Final = 300  # seconds - for configuration values

# Entity platforms supported
PLATFORMS: Final = [
    "sensor",
    "binary_sensor",
    "switch",
    "number",
    "select",
    "climate",
]

# XCC specific constants
# Descriptor files (only fetched once during setup)
DEFAULT_MENU_PAGES: Final = [
    "okruh.xml?page=0",
    "tuv1.xml",
    "biv.xml",
    "fve.xml",
]

# Entity types mapping
ENTITY_TYPE_MAPPING: Final = {
    "numeric": "number",
    "enum": "select",
    "boolean": "switch",
    "readonly": "sensor",
    "status": "binary_sensor",
}

# Device classes for sensors
DEVICE_CLASS_TEMPERATURE: Final = "temperature"
DEVICE_CLASS_PRESSURE: Final = "pressure"
DEVICE_CLASS_POWER: Final = "power"
DEVICE_CLASS_ENERGY: Final = "energy"
DEVICE_CLASS_VOLTAGE: Final = "voltage"
DEVICE_CLASS_CURRENT: Final = "current"
DEVICE_CLASS_FREQUENCY: Final = "frequency"

# Units of measurement
UNIT_CELSIUS: Final = "°C"
UNIT_KELVIN: Final = "K"
UNIT_PERCENT: Final = "%"
UNIT_WATT: Final = "W"
UNIT_KILOWATT: Final = "kW"
UNIT_KILOWATT_HOUR: Final = "kWh"
UNIT_VOLT: Final = "V"
UNIT_AMPERE: Final = "A"
UNIT_HERTZ: Final = "Hz"
UNIT_BAR: Final = "bar"
UNIT_PASCAL: Final = "Pa"
UNIT_SECONDS: Final = "s"
UNIT_MINUTES: Final = "min"
UNIT_HOURS: Final = "h"

# State classes
STATE_CLASS_MEASUREMENT: Final = "measurement"
STATE_CLASS_TOTAL: Final = "total"
STATE_CLASS_TOTAL_INCREASING: Final = "total_increasing"

# Static descriptor for STATUS.XML fields.
# STATUS.XML is a data-only endpoint; unlike other pages it has no paired descriptor XML.
# Field labels, units, and types were extracted from TRANSF.XSL (the XSL that renders the
# main-page status popup). Only the 31 fields not already covered by STAVJED1.XML are listed.
STATUS_XML_DESCRIPTOR: dict = {
    "SVYKON": {
        "friendly_name": "Výkon TČ",
        "friendly_name_en": "HP power",
        "unit": "%",
        "entity_type": "sensor",
        "writable": False,
    },
    "SCHLAZENI": {
        "friendly_name": "Režim chlazení",
        "friendly_name_en": "Cooling mode",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
    },
    "SPOZTEP": {
        "friendly_name": "Požadovaná teplota topné vody",
        "friendly_name_en": "Requested heat water temperature",
        "unit": "°C",
        "entity_type": "sensor",
        "writable": False,
    },
    "SAKTTEP": {
        "friendly_name": "Aktuální teplota topné vody",
        "friendly_name_en": "Actual heat water temperature",
        "unit": "°C",
        "entity_type": "sensor",
        "writable": False,
    },
    "STEPTUV": {
        "friendly_name": "Požadavek ohřevu TUV",
        "friendly_name_en": "DHW heating requested",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
    },
    "SAKTTEPTUV": {
        "friendly_name": "Aktuální teplota topné vody pro TUV",
        "friendly_name_en": "Actual DHW heat water temperature",
        "unit": "°C",
        "entity_type": "sensor",
        "writable": False,
    },
    "SHDOIGNORE": {
        "friendly_name": "Ignorovat HDO",
        "friendly_name_en": "Ignore LRT",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
    },
    "SHDOLOWT": {
        "friendly_name": "Ignorovat HDO pod venkovní teplotu",
        "friendly_name_en": "Ignore LRT under outdoor temperature",
        "unit": "°C",
        "entity_type": "sensor",
        "writable": False,
    },
    "SHDOSTAV": {
        "friendly_name": "Stav HDO",
        "friendly_name_en": "LRT state",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
    },
    "SSTAVJEDNOTKY": {
        "friendly_name": "Stavy venkovních jednotek dostupné",
        "friendly_name_en": "Outdoor units states available",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
    },
    "SSTAVKOTLU": {
        "friendly_name": "Stavy kotle dostupné",
        "friendly_name_en": "Boiler states available",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
    },
}
# SOBEH0–9: per-circuit run/visibility flags rendered as icon-only switchGo elements in
# TRANSF.XSL — no per-index text labels exist in the XSL, names follow XCC convention.
for _i in range(10):
    STATUS_XML_DESCRIPTOR[f"SOBEH{_i}RUN"] = {
        "friendly_name": f"Oběh {_i} běží",
        "friendly_name_en": f"Circuit {_i} running",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
    }
    STATUS_XML_DESCRIPTOR[f"SOBEH{_i}VIS"] = {
        "friendly_name": f"Oběh {_i} aktivní",
        "friendly_name_en": f"Circuit {_i} active",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
    }

# Hidden switches - fields that appear in data pages with _BOOL_i (writable) but have no
# <switch> or <choice> control in descriptor files. These are typically service technician
# settings or installation-time configuration.  We expose them as switches in HA to allow
# advanced users to control hidden features.
#
# Found by running: python find_hidden_switches.py
# Total hidden switches found: 217 across all pages
#
# Only the most useful/safe ones are exposed here. Others remain hidden to avoid
# accidental misconfiguration.
HIDDEN_SWITCHES: dict = {
    # Cooling mode configuration - enables reversible heat pump operation
    "TO-CONFIG-CHLAZENI": {
        "friendly_name": "Konfigurace chlazení topného okruhu",
        "friendly_name_en": "Heating circuit cooling mode configuration",
        "unit": "",
        "entity_type": "switch",
        "writable": True,
        "device_class": None,
        "note": "Enable cooling mode for this heating circuit (requires compatible heat pump hardware)",
    },
    # Add more hidden switches here as needed
}

# Hidden binary sensors - fields that appear in data pages with _BOOL_i (parsed as writable
# switch) but are actually read-only status outputs.  The consumption prioritizer fields
# (BLOKYSPOTREBY) are the main example: they show which consumer the heat pump is currently
# serving, not something a user would ever toggle.
#
# Like HIDDEN_SWITCHES, these entries OVERRIDE the type inferred from the _BOOL_i register
# suffix so the entity appears as a binary_sensor instead of a switch.
HIDDEN_BINARY_SENSORS: dict = {
    # Consumption-prioritizer "active" flags (BLOKYSPOTREBY = consumption block)
    # Each consumer has a -OK flag that turns 1 when the HP is currently serving it.
    # All six share the same semantics and are named systematically as
    # "HP heating/is-serving <consumer>". BLOKYSPOTREBY-OK is included here
    # (overriding the okruh.xml descriptor) because the descriptor reuses the row
    # label from the adjacent <switch prop="TO-POVOLENI"/> control ("Vypínač okruhu"
    # / "Heating circuit switch"), which describes the switch, not the status flag.
    "BLOKYSPOTREBY-OK": {
        "friendly_name": "TČ topí okruh",
        "friendly_name_en": "HP heating circuit",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
        "device_class": "running",
    },
    "BLOKYSPOTREBY1-OK": {
        "friendly_name": "TČ topí bazén 1",
        "friendly_name_en": "HP heating pool 1",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
        "device_class": "running",
    },
    "BLOKYSPOTREBY2-OK": {
        "friendly_name": "TČ topí bazénovou místnost",
        "friendly_name_en": "HP heating pool room",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
        "device_class": "running",
    },
    "BLOKYSPOTREBY3-OK": {
        "friendly_name": "TČ ohřívá TUV",
        "friendly_name_en": "HP heating DHW",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
        "device_class": "running",
    },
    "BLOKYSPOTREBY6-OK": {
        "friendly_name": "TČ ohřívá TUV 2",
        "friendly_name_en": "HP heating DHW 2",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
        "device_class": "running",
    },
    "BLOKYSPOTREBY7-OK": {
        "friendly_name": "TČ topí bazén 2",
        "friendly_name_en": "HP heating pool 2",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
        "device_class": "running",
    },
    # Attenuation flags - consumer is in setback/reduced-output mode
    "BLOKYSPOTREBY-UTLUM": {
        "friendly_name": "Okruh v útlumu",
        "friendly_name_en": "Heating circuit in attenuation",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
    },
    "BLOKYSPOTREBY1-UTLUM": {
        "friendly_name": "Bazén 1 v útlumu",
        "friendly_name_en": "Pool 1 in attenuation",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
    },
    "BLOKYSPOTREBY2-UTLUM": {
        "friendly_name": "Bazénová místnost v útlumu",
        "friendly_name_en": "Pool room in attenuation",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
    },
    "BLOKYSPOTREBY3-UTLUM": {
        "friendly_name": "TUV v útlumu",
        "friendly_name_en": "DHW in attenuation",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
    },
    "BLOKYSPOTREBY6-UTLUM": {
        "friendly_name": "TUV 2 v útlumu",
        "friendly_name_en": "DHW 2 in attenuation",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
    },
    "BLOKYSPOTREBY7-UTLUM": {
        "friendly_name": "Bazén 2 v útlumu",
        "friendly_name_en": "Pool 2 in attenuation",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
    },
    # Block status indicators: each is the `prop` of a descriptor <block> (the
    # block's run icon), never an input element, so nothing in the web UI writes it.
    "TUVSANITACEVYSTUP": {
        "friendly_name": "Sanitace TUV běží",
        "friendly_name_en": "DHW sanitation active",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
        "device_class": "running",
    },
    "TCRVYSTUP": {
        "friendly_name": "Cirkulace TUV běží",
        "friendly_name_en": "DHW circulation running",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
        "device_class": "running",
    },
    "BIVALENCE": {
        "friendly_name": "Bivalentní zdroj aktivní",
        "friendly_name_en": "Auxiliary source active",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
        "device_class": "running",
    },
    "ALTERNATIVNIREZIMAKTIVNI": {
        "friendly_name": "Alternativní režim aktivní",
        "friendly_name_en": "Alternative mode active",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
        "device_class": "running",
    },
}

ENGLISH_NAME_OVERRIDES: dict[str, dict[str, str]] = {
    # The heating-circuit descriptor translates the individual column labels
    # but omits text_en for the parent row ("Přetápění z FVE").  Supply complete
    # names so English mode never combines that Czech prefix with English text.
    "TO-FVEPRETOPENI-PRIORITA": {
        "friendly_name_en": "PV overheating - Priority"
    },
    "TO-FVEPRETOPENI-PREBYTEK": {
        "friendly_name_en": "PV overheating - Minimum surplus"
    },
    "TO-FVEPRETOPENI-T": {
        "friendly_name_en": "PV overheating - Overheat by"
    },
    "TO-FVEPRETOPENI-POVOLENI": {
        "friendly_name_en": "PV overheating - Enable"
    },
    "FVESTATS-SSR-OUTPUT0": {"friendly_name_en": "SSR output 1"},
    "FVESTATS-SSR-OUTPUT1": {"friendly_name_en": "SSR output 2"},
    "FVESTATS-SSR-OUTPUT2": {"friendly_name_en": "SSR output 3"},
    "FVESTATS-SSR-SPOTREBASUM": {"friendly_name_en": "Total SSR power"},
    "FVE-SSR-OUTPUT0-ENABLED": {"friendly_name_en": "SSR output 1 enabled"},
    "FVE-NZUCHARGELIMITENABLED": {
        "friendly_name_en": (
            "Charge battery only after the permitted grid export is reached"
        )
    },
    "FVESTATS-NZUCHARGELIMITACTIVE": {
        "friendly_name_en": "Charging limitation active"
    },
    "FVE-NODISCHRGLOWPRICEENABLED": {
        "friendly_name_en": (
            "Disable battery discharge when the electricity price is low"
        )
    },
    "FVE-NODISCHRGLOWPRICE": {
        "friendly_name_en": (
            "Do not discharge battery below this electricity price"
        )
    },
    "FVE-CHARGEATCHEAPHOUR": {
        "friendly_name_en": (
            "Charge battery from the grid when the electricity price is low"
        )
    },
    "FVE-CHARGEATCHEAPMAXPRICE": {
        "friendly_name_en": (
            "Charge battery from the grid below this electricity price"
        )
    },
    "FVE-CHARGEATCHEAPMAXSOC": {
        "friendly_name_en": "Stop grid charging above this battery SOC"
    },
    "FVE-CHARGEATCHEAPCHRGPOWER": {"friendly_name_en": "Grid charging power"},
}

for _slot in range(3):
    ENGLISH_NAME_OVERRIDES[f"FLASH-HEADER{_slot}-NAME"] = {
        "friendly_name_en": f"Backup slot {_slot + 1} name"
    }
    ENGLISH_NAME_OVERRIDES[f"FLASH-HEADER{_slot}-VERSION"] = {
        "friendly_name_en": f"Backup slot {_slot + 1} version"
    }
    ENGLISH_NAME_OVERRIDES[f"FLASH-HEADER{_slot}-DATETIME"] = {
        "friendly_name_en": f"Backup slot {_slot + 1} date"
    }

# Room zones (mzona.xml, shared by every MZONA1<n>.XML). Keyed by the page's
# own prop; the MZONA<n>-* entities inherit these through the twin lookup.
# Only what the descriptor gets wrong or leaves out:
#   * the two block indicators are status outputs, not switches
#   * the row switch is labelled "Heating circuit switch" in English
#   * HYSTEREZE shares the requested-temperature row and is hidden by a
#     visibility condition, so the parser never describes it
#   * the remaining temperature differences carry no unit
MZONA_DESCRIPTOR: dict = {
    "MULTIZONOVEOVLADANISTATS-ZONA-OK": {
        "friendly_name": "Zóna aktivní",
        "friendly_name_en": "Zone active",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
        "device_class": "running",
    },
    "MULTIZONOVEOVLADANISTATS-ZONA-UTLUM": {
        "friendly_name": "Zóna v útlumu",
        "friendly_name_en": "Zone in attenuation",
        "unit": "",
        "entity_type": "binary_sensor",
        "writable": False,
        "device_class": "running",
    },
    "MULTIZONOVEOVLADANI-ZONA-POVOLENI": {
        "friendly_name": "Vypínač zóny",
        "friendly_name_en": "Zone switch",
        "unit": "",
        "entity_type": "switch",
        "writable": True,
    },
    "MULTIZONOVEOVLADANI-ZONA-HYSTEREZE": {
        "friendly_name": "Hystereze teploty prostoru",
        "friendly_name_en": "Room temperature hysteresis",
        "entity_type": "number",
        "data_type": "real",
        "min": None,
        "max": None,
        "step": None,
        "unit": "°C",
        "unit_en": "°C",
        "device_class": "temperature",
        "writable": True,
    },
    "MULTIZONOVEOVLADANI-ZONA-HYSTEREZEPREPNUTIREZIMU": {
        "friendly_name": "Hystereze přepnutí režimu",
        "friendly_name_en": "Mode change hysteresis",
        "entity_type": "number",
        "data_type": "real",
        "min": None,
        "max": None,
        "step": None,
        "unit": "°C",
        "unit_en": "°C",
        "device_class": "temperature",
        "writable": True,
    },
    "MULTIZONOVEOVLADANI-ZONA-UTLUM": {
        "friendly_name": "Útlum o",
        "friendly_name_en": "Attenuation by",
        "entity_type": "number",
        "data_type": "real",
        "min": None,
        "max": None,
        "step": None,
        "unit": "°C",
        "unit_en": "°C",
        "device_class": "temperature",
        "writable": True,
    },
}

# Props a descriptor offers as a control that must stay read-only in HA.
READ_ONLY_PINS: dict = {
    # nast.xml puts nine buttons on this one register: save, load and delete
    # for each of three settings backups, told apart only by the value written.
    # One entity cannot stand for nine actions, and a wrong value overwrites or
    # deletes the heat pump's settings.
    "FLASH-READWRITE": {
        "friendly_name": "Záloha nastavení - příkaz",
        "friendly_name_en": "Settings backup command",
        "unit": "",
        "entity_type": "sensor",
        "writable": False,
    },
}

# Single descriptor-override table consumed by the coordinator at descriptor-load time.
# Sources are grouped above purely for readability; semantically all entries replace any
# config inferred from descriptor XML or from the _BOOL_i register suffix:
#   * STATUS_XML_DESCRIPTOR  — metadata for STATUS.XML (no paired descriptor file)
#   * HIDDEN_SWITCHES        — promotes hidden _BOOL_i fields to writable switches
#   * HIDDEN_BINARY_SENSORS  — pins read-only _BOOL_i status fields as binary_sensor
#   * MZONA_DESCRIPTOR       — fixes for the shared room-zone descriptor
#   * READ_ONLY_PINS         — controls that must not be offered in HA
#   * HEADER_DESCRIPTOR      — the status line every data page starts with
# Add new manual overrides to whichever of the source dicts fits the intent.
# Every data page starts with the same status line; no descriptor describes it.
# These belong to the controller itself, not to whichever page is read first.
MAIN_DEVICE: Final = "CONTROLLER"
HEADER_DESCRIPTOR: dict = {
    "SVENKU": {
        "friendly_name": "Venkovní teplota",
        "friendly_name_en": "Outside temperature",
        "unit": "°C",
        "entity_type": "sensor",
        "writable": False,
        "device": MAIN_DEVICE,
    },
    "SCAS": {
        "friendly_name": "Čas regulátoru",
        "friendly_name_en": "Controller time",
        "unit": "",
        "entity_type": "sensor",
        "data_type": "datetime",
        "writable": False,
        "device": MAIN_DEVICE,
    },
    "SCHYBA": {
        "friendly_name": "Kód chyby",
        "friendly_name_en": "Error code",
        "unit": "",
        "entity_type": "sensor",
        "writable": False,
        "device": MAIN_DEVICE,
    },
    "SNAZEV1": {
        "friendly_name": "Typ jednotky",
        "friendly_name_en": "Unit model",
        "unit": "",
        "entity_type": "sensor",
        "data_type": "string",
        "writable": False,
        "device": MAIN_DEVICE,
    },
    "SNAZEV2": {
        "friendly_name": "Název instalace",
        "friendly_name_en": "Installation name",
        "unit": "",
        "entity_type": "sensor",
        "data_type": "string",
        "writable": False,
        "device": MAIN_DEVICE,
    },
}

DESCRIPTOR_OVERRIDES: dict = {
    **HEADER_DESCRIPTOR,
    **STATUS_XML_DESCRIPTOR,
    **HIDDEN_SWITCHES,
    **HIDDEN_BINARY_SENSORS,
    **MZONA_DESCRIPTOR,
    **READ_ONLY_PINS,
}
