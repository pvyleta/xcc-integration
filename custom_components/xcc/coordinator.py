"""Data update coordinator for XCC Heat Pump Controller integration."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_IP_ADDRESS,
    CONF_PASSWORD,
    CONF_USERNAME,
    MAJOR_VERSION,
    MINOR_VERSION,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    DEFAULT_LANGUAGE,
    DEFAULT_MENU_PAGES,
    DEFAULT_MISSING_PAGE_ALERT_POLLS,
    DEFAULT_POLL_TIMEOUT,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_TIMEOUT,
    DESCRIPTOR_OVERRIDES,
    MAIN_DEVICE,
    ENGLISH_NAME_OVERRIDES,
    DOMAIN,
    LANGUAGE_ENGLISH,
)
from .entity_helpers import (
    circuit_page_name,
    format_entity_id_suffix,
    infer_entity_type_from_attributes,
    lookup_with_normalized_fallback,
    missing_data_pages,
    next_gather_health,
    configured_language,
    device_key_of_page,
    configured_scan_interval,
    normalize_property_name,
    process_entities as _process_entities_core,
    qualify_circuit_name,
)
from .pages import (
    UNLISTED_PAGES,
    Block,
    MenuPage,
    blocks_of,
    pages_to_probe,
    pages_to_read,
    parse_menu,
    selected_pages,
    unlisted_pages,
)
from .value_writer import format_register_value, resolve_write_target
from .system_faults import FaultTracker, fault_definitions

_LOGGER = logging.getLogger(__name__)

FAULT_DEFINITION_ATTEMPTS = 3

# HA 2026.8 added via_device_id (a device registry id) and deprecated the
# (domain, identifier) via_device tuple, removed in 2027.8. Older cores reject
# via_device_id outright.
_HAS_VIA_DEVICE_ID = (MAJOR_VERSION, MINOR_VERSION) >= (2026, 8)


class XCCDataUpdateCoordinator(DataUpdateCoordinator):
    """Class to manage fetching data from the XCC controller."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the coordinator."""
        self.entry = entry
        self.ip_address = entry.data[CONF_IP_ADDRESS]
        self.username = entry.data[CONF_USERNAME]
        self.password = entry.data[CONF_PASSWORD]

        # Set language preference from config or default
        self.language = configured_language(
            entry.data, entry.options, DEFAULT_LANGUAGE
        )

        # Set update interval from config or default
        scan_interval = configured_scan_interval(
            entry.data, entry.options, DEFAULT_SCAN_INTERVAL
        )
        update_interval = timedelta(seconds=scan_interval)

        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=update_interval,
        )

        # Store discovered entities and their metadata
        self.entities: dict[str, dict[str, Any]] = {}
        self.device_info: dict[str, Any] = {}
        # Registry id of the main controller device, set by async_setup_entry.
        self.main_device_id: str | None = None
        self._client = None  # Persistent XCC client for session reuse
        self.descriptor_parser = None  # Parser for entity type detection
        self.entity_configs = {}  # Cached entity configurations
        self.system_faults = FaultTracker()
        self._fault_definition_attempts = 0

        # One-shot flag set by ``async_setup_entry`` when the user opted in
        # to entity-ID regeneration. ``XCCEntity._migrate_legacy_entity_id``
        # consults this attribute to decide whether to rewrite legacy
        # IP-baked entity_ids on ``async_added_to_hass``. Default False so
        # history attached to existing entity_ids is preserved by default.
        self.regenerate_entity_ids: bool = False

        # The controller's menu and what is read from it (see pages.py).
        self.menu: list[MenuPage] = []
        self._menu_loaded = False
        self._descriptor_xml: dict[str, str] = {}  # descriptor page -> XML
        self._blocks: list[Block] = []  # conditions qualified per data page
        self._absent_pages: set[str] = set()  # data pages answering 404
        self._values: dict[str, str] = {}  # prop -> value, as last read
        self._probed_pages: set[str] = set()  # read once to learn a condition
        self.device_names: dict[str, tuple[str, str]] = {}  # device key -> (cs, en)

        self._update_lock = asyncio.Lock()  # Prevent concurrent updates
        self._last_update_time = 0  # Track last update time
        self._min_update_interval = 1.0  # Minimum 1 second between updates

        # Data-gathering health. A flaky controller can keep dropping some data
        # pages while the poll still "succeeds" (fetch_pages returns "Error:"
        # strings for the missed pages), leaving those entities silently stale.
        # These streaks drive binary_sensor.xcc_data_incomplete + a Repairs issue.
        self.missing_page_alert_polls = DEFAULT_MISSING_PAGE_ALERT_POLLS
        self.consecutive_incomplete_polls = 0  # successful polls missing >=1 page
        self.consecutive_failed_polls = 0  # polls where the whole update raised
        self.degraded_polls = 0  # polls in a row that were either of the two
        self.last_missing_pages: list[str] = []
        self.last_failed_probes: set[str] = set()  # visibility still unknown
        self.last_poll_failed = False  # was the most recent poll a total failure?
        self.expected_page_count = 0
        self.gathered_page_count = 0

    @property
    def data_gathering_degraded(self) -> bool:
        """True once pages have been missing (or the update failing) for the
        alert threshold of consecutive polls."""
        return self.degraded_polls >= self.missing_page_alert_polls

    @property
    def last_poll_complete(self) -> bool:
        """True when the last poll read, or ruled out, every selected page.

        Only then does a missing entity mean that its page is not in use.
        """
        return not (
            self.last_poll_failed or self.last_missing_pages or self.last_failed_probes
        )

    def _note_gather_result(
        self, missing: list[str], poll_failed: bool, expected: int = 0
    ) -> None:
        """Fold one poll into the health streaks and raise/clear the Repairs issue."""
        self.consecutive_incomplete_polls, self.consecutive_failed_polls = (
            next_gather_health(
                missing,
                poll_failed,
                self.consecutive_incomplete_polls,
                self.consecutive_failed_polls,
            )
        )
        self.degraded_polls = self.degraded_polls + 1 if poll_failed or missing else 0
        self.last_poll_failed = poll_failed
        if not poll_failed:
            self.expected_page_count = expected
            self.gathered_page_count = expected - len(missing)
            self.last_missing_pages = missing
            if missing:
                _LOGGER.warning(
                    "XCC gathered %d/%d data pages (missing: %s) — incomplete poll %d/%d",
                    self.gathered_page_count,
                    expected,
                    ", ".join(missing),
                    self.consecutive_incomplete_polls,
                    self.missing_page_alert_polls,
                )
        issue_id = f"data_gathering_degraded_{self.ip_address}"
        if self.data_gathering_degraded:
            # Describe the *current* state: a total failure this poll overrides a
            # stale partial-page snapshot from before it went fully unreachable.
            if self.last_poll_failed:
                missing_txt = "all pages (controller unreachable / update failing)"
            elif self.last_missing_pages:
                missing_txt = ", ".join(self.last_missing_pages)
            else:
                missing_txt = "some pages"
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue_id,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="data_gathering_degraded",
                translation_placeholders={
                    "ip": self.ip_address,
                    "polls": str(self.degraded_polls),
                    "missing": missing_txt,
                },
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
        if poll_failed and not self.last_update_success:
            # Home Assistant tells the entities about the first failed poll
            # only, and the alert is due some polls later.
            self.async_update_listeners()

    async def _async_update_data(self) -> dict[str, Any]:
        """Update data via library."""
        import time

        # Check if we need to throttle updates
        current_time = time.time()
        if current_time - self._last_update_time < self._min_update_interval:
            _LOGGER.debug("Throttling update request - too soon after last update")
            return self.data or {}

        # Use lock to prevent concurrent updates
        async with self._update_lock:
            # Double-check after acquiring lock
            current_time = time.time()
            if current_time - self._last_update_time < self._min_update_interval:
                _LOGGER.debug("Another update completed while waiting for lock")
                return self.data or {}

            _LOGGER.debug("Starting data update for XCC controller %s", self.ip_address)
            self._last_update_time = current_time

        try:
            # Import XCC client here to avoid import issues
            from .xcc_client import (
                PAGE_NOT_FOUND,
                XCCAuthError,
                XCCClient,
                ordered_unique_pages,
                parse_xml_entities,
            )

            # Create or reuse persistent client for session management
            if self._client is None:
                _LOGGER.debug(
                    "Creating new XCC client for %s with username %s",
                    self.ip_address,
                    self.username,
                )

                # Use Home Assistant's config directory for cookie storage
                cookie_file = f"{self.hass.config.config_dir}/.xcc_session_{self.ip_address.replace('.', '_')}.json"

                # Kept only once connected: a client whose login failed has no
                # session, and reusing it would fail every later poll.
                client = XCCClient(
                    ip=self.ip_address,
                    username=self.username,
                    password=self.password,
                    cookie_file=cookie_file,
                )
                await client.__aenter__()
                self._client = client
            else:
                _LOGGER.debug("Reusing existing XCC client for %s", self.ip_address)

            client = self._client

            # First run: the menu, then the descriptor of every page read.
            # Nothing is polled before all of them are in: an entity created
            # without its descriptor would get the wrong type and device.
            if not self._menu_loaded:
                await self._load_pages(client)

            # Diagnostics stay separate from generic discovery: no reset controls.
            self.system_faults.available = False
            if (
                not self.system_faults.definitions
                and self._fault_definition_attempts < FAULT_DEFINITION_ATTEMPTS
            ):
                # Capped: a controller without the page must not cost a request
                # every poll, a transient miss at startup must not lose the sensor.
                self._fault_definition_attempts += 1
                try:
                    descriptor = await client.fetch_page("diag.xml?tab=1")
                    self.system_faults.definitions = fault_definitions(
                        descriptor, self.language == LANGUAGE_ENGLISH
                    )
                except Exception as err:
                    _LOGGER.debug("XCC fault definitions unavailable: %s", err)

            # Read what the controller would show. A block's visibility hangs
            # on values of its own menu page, so the first poll needs a second
            # round for the pages the first one reveals; later polls know.
            # When nothing is left to read, a page whose block hangs on a
            # value no page has given yet is read once per coordinator to
            # learn it (pages_to_probe); it counts as data only if a later
            # round shows it.
            loop = asyncio.get_running_loop()
            deadline = loop.time() + DEFAULT_POLL_TIMEOUT
            data_pages: list[str] = []
            pages_data: dict[str, str] = {}
            parsed: dict[str, list[dict[str, Any]]] = {}
            probe_parsed: dict[str, list[dict[str, Any]]] = {}
            failed_probes: set[str] = set()
            for _round in range(6):
                wanted = [
                    page
                    for page in ordered_unique_pages(
                        pages_to_read(self._blocks, self._values)
                    )
                    if page not in pages_data and page not in self._absent_pages
                ]
                if _round == 0 and self.system_faults.definitions:
                    wanted.append("DIAG1.XML")
                wanted = [p for p in wanted if p not in probe_parsed]
                if not wanted:
                    probes = [
                        page
                        for page in pages_to_probe(self._blocks, self._values)
                        if page not in pages_data
                        and page not in probe_parsed
                        and page not in self._absent_pages
                        and page not in self._probed_pages
                        and page not in failed_probes
                    ]
                    if not probes:
                        break
                    fetched = await client.fetch_pages(
                        probes,
                        page_timeout=DEFAULT_TIMEOUT,
                        total_timeout=max(deadline - loop.time(), 0),
                    )
                    for page_name, xml_content in fetched.items():
                        if xml_content == PAGE_NOT_FOUND:
                            self._absent_pages.add(page_name)
                        elif xml_content.startswith("Error:"):
                            # Tried again at the next poll.
                            failed_probes.add(page_name)
                        else:
                            self._probed_pages.add(page_name)
                            probe_parsed[page_name] = parse_xml_entities(
                                xml_content, page_name
                            )
                            for entity in probe_parsed[page_name]:
                                self._values.setdefault(
                                    entity["attributes"]["field_name"],
                                    entity["state"],
                                )
                    continue
                data_pages.extend(wanted)
                _LOGGER.debug("Fetching %d XCC data pages: %s", len(wanted), wanted)
                fetched = await client.fetch_pages(
                    wanted,
                    page_timeout=DEFAULT_TIMEOUT,
                    total_timeout=max(deadline - loop.time(), 0),
                )
                for page_name, xml_content in fetched.items():
                    if xml_content == PAGE_NOT_FOUND:
                        # Not a failure: the controller has no such page.
                        _LOGGER.info(
                            "XCC controller has no page %s; not polling it", page_name
                        )
                        self._absent_pages.add(page_name)
                        data_pages.remove(page_name)
                        continue
                    pages_data[page_name] = xml_content
                    if page_name == "DIAG1.XML":
                        self._update_faults(xml_content)
                    elif xml_content.startswith("Error:"):
                        _LOGGER.warning(
                            "Error fetching page %s: %s", page_name, xml_content
                        )
                    else:
                        parsed[page_name] = parse_xml_entities(xml_content, page_name)
                        for entity in parsed[page_name]:
                            self._values[entity["attributes"]["field_name"]] = entity[
                                "state"
                            ]

            self.last_failed_probes = failed_probes

            # A probed page the values now show is data like any other.
            for page_name in pages_to_read(self._blocks, self._values):
                if page_name in probe_parsed and page_name not in parsed:
                    parsed[page_name] = probe_parsed[page_name]
                    pages_data[page_name] = "probed"
                    data_pages.append(page_name)

            # The first entity per prop wins (process_entities): in page order,
            # not in the order the rounds happened to read them.
            all_entities = [
                entity
                for page_name in ordered_unique_pages(list(parsed))
                for entity in parsed[page_name]
            ]

            missing_pages = missing_data_pages(data_pages, pages_data)
            # Per-page timeouts never raise, so an unreachable controller would
            # otherwise "succeed" with no entities instead of going unavailable.
            if data_pages and len(missing_pages) == len(set(data_pages)):
                raise UpdateFailed(
                    f"no data page fetched ({len(missing_pages)} failed)"
                )

            # Log consolidated parsing results
            _LOGGER.debug(
                "Parsed %d entities from %d pages", len(all_entities), len(pages_data)
            )
            processed_data = self._process_entities(all_entities)

            # Record data-gathering health: which expected data pages failed to
            # fetch this poll (fetch_pages returns "Error:" for the ones it missed).
            self._note_gather_result(
                missing_pages,
                poll_failed=False,
                expected=len(data_pages),
            )

            # Log summary of processed data
            entity_counts = {key: len(value) for key, value in processed_data.items()}
            _LOGGER.debug("XCC data update successful: %s", entity_counts)

            # Update device info on first successful fetch
            if not self.device_info:
                # Language-aware main controller name
                if self.language == LANGUAGE_ENGLISH:
                    controller_name = f"XCC Controller ({self.ip_address})"
                    controller_model = "Heat Pump Controller"
                else:
                    controller_name = f"XCC Regulátor ({self.ip_address})"
                    controller_model = "Regulátor tepelného čerpadla"

                self.device_info = {
                    "identifiers": {(DOMAIN, self.ip_address)},
                    "name": controller_name,
                    "manufacturer": "XCC",
                    "model": controller_model,
                    "sw_version": "Unknown",
                    "configuration_url": f"http://{self.ip_address}",
                }

                # Initialize device info for all sub-devices
                self._init_device_info()

            return processed_data

        except TimeoutError as err:
            _LOGGER.error(
                "Timeout communicating with XCC controller %s: %s", self.ip_address, err
            )
            self._note_gather_result([], poll_failed=True)
            raise UpdateFailed(
                f"Timeout communicating with XCC controller: {err}"
            ) from err
        except Exception as err:
            _LOGGER.error(
                "Error communicating with XCC controller %s: %s", self.ip_address, err
            )
            # Refused credentials are not a gather failure. Matched by type: a
            # connection error can mention LOGIN.XML without being one.
            if isinstance(err, XCCAuthError):
                raise ConfigEntryAuthFailed(f"Authentication failed: {err}") from err
            self._note_gather_result([], poll_failed=True)
            raise UpdateFailed(
                f"Error communicating with XCC controller: {err}"
            ) from err

    def _update_faults(self, xml_content: str) -> None:
        """Fold DIAG1.XML into the fault tracker; both edges go to the log."""
        try:
            changes = self.system_faults.update(xml_content)
        except Exception as err:
            _LOGGER.debug("XCC system fault snapshot unavailable: %s", err)
            return
        for code, label, active in changes:
            # Warning level preserves both edges at HA's default level.
            _LOGGER.warning(
                "XCC system fault %s: %s (%s)",
                "ACTIVE" if active else "CLEARED", label, code,
            )

    def _process_entities(self, entities: list[dict[str, Any]]) -> dict[str, Any]:
        """Process raw entities into organized data structure with priority-based device assignment.

        Thin wrapper around :func:`entity_helpers.process_entities` — keeps the
        pipeline pure (and therefore unit-testable without Home Assistant) and
        lets the coordinator stay in charge of stateful bookkeeping
        (``self.entities`` merge, per-page logging).
        """
        # Per-page descriptor stats, logged before the priority pass so the
        # summary line matches what process_entities will act on.
        descriptor_stats_by_page: dict[str, dict[str, list[str]]] = {}
        for entity in entities:
            prop = entity["attributes"]["field_name"]
            page = entity["attributes"].get("page", "unknown")
            has_descriptor = prop in self.entity_configs
            is_nast_entity = page.upper().startswith("NAST")
            bucket = descriptor_stats_by_page.setdefault(
                page, {"with": [], "without": []}
            )
            if has_descriptor or is_nast_entity:
                bucket["with"].append(prop)
            else:
                bucket["without"].append(prop)

        page_stats = []
        for page, stats in descriptor_stats_by_page.items():
            with_count = len(stats["with"])
            without_count = len(stats["without"])
            if with_count and without_count:
                page_stats.append(f"{page}(✅{with_count}/❌{without_count})")
            elif with_count:
                page_stats.append(f"{page}(✅{with_count})")
            elif without_count:
                page_stats.append(f"{page}(❌{without_count})")
        if page_stats:
            _LOGGER.debug(
                "📊 Descriptors: %d entities, %d configs | %s",
                len(entities), len(self.entity_configs), " | ".join(page_stats),
            )

        processed_data, entities_metadata = _process_entities_core(
            entities, self.entity_configs, self.language
        )

        # Merge into the long-lived entities map the rest of the coordinator /
        # platform layer reads from.
        self.entities.update(entities_metadata)

        entity_counts = {
            "switches": len(processed_data["switches"]),
            "binary_sensors": len(processed_data["binary_sensors"]),
            "numbers": len(processed_data["numbers"]),
            "selects": len(processed_data["selects"]),
            "buttons": len(processed_data["buttons"]),
            "sensors": len(processed_data["sensors"]),
            "total": len(processed_data["entities"]),
        }
        _LOGGER.debug("=== COORDINATOR ENTITY PROCESSING COMPLETE ===")
        _LOGGER.debug("Final entity distribution: %s", entity_counts)
        _LOGGER.debug(
            "Returning processed_data with keys: %s", list(processed_data.keys())
        )
        return processed_data

    def _format_entity_id(self, prop: str) -> str:
        """Format XCC property name into valid Home Assistant entity ID suffix."""
        return format_entity_id_suffix(prop)

    def _get_friendly_name(self, descriptor_config: dict[str, Any], prop: str) -> str:
        """Get friendly name based on language preference."""
        if self.language == LANGUAGE_ENGLISH:
            # Prefer English, fallback to Czech, then prop
            name = (
                descriptor_config.get("friendly_name_en")
                or descriptor_config.get("friendly_name")
                or prop
            )
        else:
            # Prefer Czech, fallback to English, then prop
            name = (
                descriptor_config.get("friendly_name")
                or descriptor_config.get("friendly_name_en")
                or prop
            )
        return self.qualify_circuit_name(name, prop)

    def qualify_circuit_name(self, name: str, prop: str) -> str:
        """Prefix a secondary circuit's name with that circuit's live PAGENAME."""
        return qualify_circuit_name(name, prop, circuit_page_name(self.entities, prop))

    def _init_device_info(self) -> None:
        """Initialize device info for all sub-devices."""
        # Device names and descriptions with language support
        if self.language == LANGUAGE_ENGLISH:
            device_configs = {
                "SPOT": {"name": "Spot Prices", "model": "Energy Market Data"},
                "FVEINV": {"name": "PV Inverter", "model": "Solar Inverter Monitor"},
                "FVE": {"name": "Solar PV System", "model": "Photovoltaic Controller"},
                "BIV": {"name": "Auxiliary Source", "model": "Bivalent Auxiliary Source"},
                "BIVTUV": {"name": "DHW Bivalent Source", "model": "External DHW Heater"},
                "OKRUH": {"name": "Heating Circuits", "model": "Heating Zone Controller"},
                "MZONA": {"name": "Room Zones", "model": "Multi-Zone Room Control"},
                "TUV1": {"name": "Hot Water System", "model": "Domestic Hot Water"},
                "TUV2": {"name": "Hot Water System 2", "model": "Domestic Hot Water"},
                "BAZEN1": {"name": "Pool 1", "model": "Pool Heating"},
                "BAZEN2": {"name": "Pool 2", "model": "Pool Heating"},
                "BAZMIST": {"name": "Pool Room", "model": "Pool Room Heating"},
                "SOLAR": {"name": "Solar Thermal", "model": "Solar Thermal Controller"},
                "AKU": {"name": "Buffer Tank", "model": "Thermal Storage"},
                "POCASI": {"name": "Weather", "model": "Weather Forecast"},
                "STAVJED": {"name": "Unit Status", "model": "System Status Monitor"},
                "NAST": {"name": "Heat Pump Settings", "model": "HP Configuration & Calibration"},
                "XCC_HIDDEN_SETTINGS": {"name": "Hidden Settings", "model": "Advanced Configuration"},
            }
        else:
            # Czech language
            device_configs = {
                "SPOT": {"name": "Spotové ceny", "model": "Data energetického trhu"},
                "FVEINV": {"name": "FV Měnič", "model": "Monitor solárního měniče"},
                "FVE": {"name": "Fotovoltaický systém", "model": "Fotovoltaický regulátor"},
                "BIV": {"name": "Bivalentní zdroj", "model": "Bivalentní zdroj"},
                "BIVTUV": {"name": "Bivalentní zdroj TUV", "model": "Externí ohřev TUV"},
                "OKRUH": {"name": "Topné okruhy", "model": "Regulátor topných zón"},
                "MZONA": {"name": "Zóny místností", "model": "Multizónové ovládání"},
                "TUV1": {"name": "Systém teplé vody", "model": "Teplá užitková voda"},
                "TUV2": {"name": "Systém teplé vody 2", "model": "Teplá užitková voda"},
                "BAZEN1": {"name": "Bazén 1", "model": "Ohřev bazénu"},
                "BAZEN2": {"name": "Bazén 2", "model": "Ohřev bazénu"},
                "BAZMIST": {"name": "Bazénová místnost", "model": "Ohřev bazénové místnosti"},
                "SOLAR": {"name": "Solární systém", "model": "Regulátor solárního ohřevu"},
                "AKU": {"name": "Akumulační nádrž", "model": "Tepelná akumulace"},
                "POCASI": {"name": "Počasí", "model": "Předpověď počasí"},
                "STAVJED": {"name": "Stav jednotky", "model": "Monitor stavu systému"},
                "NAST": {"name": "Nastavení TČ", "model": "Konfigurace a kalibrace TČ"},
                "XCC_HIDDEN_SETTINGS": {"name": "Skrytá nastavení", "model": "Pokročilá konfigurace"},
            }

        self.sub_device_info = {}
        for device_name, config in device_configs.items():
            self.sub_device_info[device_name] = {
                "identifiers": {(DOMAIN, f"{self.ip_address}_{device_name}")},
                # Sub-device name is intentionally IP-free so the grey
                # subtitle that has_entity_name renders in cards/dialogs is
                # short (e.g. "AW16-3P"). Multi-controller installs stay
                # distinguishable via the IP-namespaced identifiers above
                # and via_device link to the parent XCC Controller entry.
                "name": config["name"],
                "manufacturer": "XCC",
                "model": config["model"],
                "sw_version": "Unknown",
                "configuration_url": f"http://{self.ip_address}",
                **self._parent_device_link(),
            }

    def _parent_device_link(self) -> dict[str, Any]:
        """Return the device_info entry linking a sub-device to the controller."""
        if _HAS_VIA_DEVICE_ID and self.main_device_id:
            return {"via_device_id": self.main_device_id}
        return {"via_device": (DOMAIN, self.ip_address)}

    def set_main_device_id(self, device_id: str) -> None:
        """Record the registered controller device and relink the sub-devices."""
        self.main_device_id = device_id
        self._init_device_info()

    def get_device_info_for_entity(self, entity_id: str) -> dict[str, Any]:
        """Get device info for a specific entity."""
        entity_data = self.entities.get(entity_id)
        if not entity_data:
            # Fallback to main device
            return self.device_info

        device_name = entity_data.get("device")
        if (
            not device_name
            or device_name == MAIN_DEVICE
            or not hasattr(self, "sub_device_info")
        ):
            return self.device_info
        if device_name not in self.sub_device_info:
            # A page of no built-in device (ventilation, meters, ...): its own
            # device, named as the controller's menu names the page.
            czech, english = self.device_names.get(device_name, ("", ""))
            name = (english if self.language == LANGUAGE_ENGLISH else czech) or czech
            self.sub_device_info[device_name] = {
                "identifiers": {(DOMAIN, f"{self.ip_address}_{device_name}")},
                "name": name or english or device_name.title(),
                "manufacturer": "XCC",
                "model": device_name,
                "configuration_url": f"http://{self.ip_address}",
                **self._parent_device_link(),
            }
        return self.sub_device_info[device_name]

    async def async_force_update(self) -> None:
        """Force an immediate update of all entity values."""
        _LOGGER.debug("🔄 FORCING IMMEDIATE COORDINATOR UPDATE")
        self._update_source = "force_update"
        await self.async_request_refresh()

    def _determine_entity_type(self, entity: dict[str, Any]) -> str:
        """Determine the appropriate Home Assistant entity type for an XCC entity."""
        return infer_entity_type_from_attributes(entity)

    def get_entity_data(self, entity_id: str) -> dict[str, Any] | None:
        """Get entity data by ID."""
        return self.entities.get(entity_id)

    def get_entities_by_type(self, entity_type: str) -> dict[str, dict[str, Any]]:
        """Get all entities of a specific type."""
        return {
            entity_id: entity_data
            for entity_id, entity_data in self.entities.items()
            if entity_data["type"] == entity_type
        }

    async def async_set_entity_value(self, entity_id: str, value: Any) -> bool:
        """Write ``value`` to the register ``entity_id`` was read from.

        Returns False (after logging why) when there is no such register or the
        controller did not take the write; the platforms turn that into an
        error for the caller.
        """
        target = resolve_write_target(entity_id, self.entities)
        if target is None:
            _LOGGER.error(
                "Cannot write %s: no controller register has been read for it",
                entity_id,
            )
            return False
        if self._client is None:
            _LOGGER.error("Cannot write %s: not connected to the controller", entity_id)
            return False

        text = format_register_value(target.register, value)
        _LOGGER.debug(
            "Writing %s (%s): %s=%s on %s",
            entity_id, target.prop, target.register, text, target.page,
        )
        if not await self._client.write_register(target.page, target.register, text):
            _LOGGER.error(
                "Controller did not accept %s=%s for %s", target.prop, text, entity_id
            )
            return False
        await self.async_request_refresh()
        return True

    async def async_shutdown(self) -> None:
        """Shutdown the coordinator and clean up resources."""
        if self._client is not None:
            _LOGGER.debug("Closing persistent XCC client for %s", self.ip_address)
            try:
                await self._client.__aexit__(None, None, None)
            except Exception as err:
                _LOGGER.warning("Error closing XCC client: %s", err)
            finally:
                self._client = None

    async def _load_pages(self, client) -> None:
        """Read the menu and the descriptors of the selected pages.

        Raises when a page cannot be read for a reason that may pass (timeout,
        HTTP 500): the caller reports the poll as failed and the next one, or
        Home Assistant's setup retry, starts over. A page the controller does
        not have (HTTP 404) is left out.
        """
        from .descriptor_parser import XCCDescriptorParser
        from .xcc_client import XCCPageNotFound, qualify_page_prop

        try:
            menu = parse_menu(await client.fetch_page("main.xml"))
        except XCCPageNotFound:
            menu = []
        if not menu:
            _LOGGER.warning(
                "XCC controller %s lists no pages in main.xml; reading the "
                "default set",
                self.ip_address,
            )
            menu = [
                MenuPage(url=url, name="", name_en="", in_use=True)
                for url in DEFAULT_MENU_PAGES
            ]
        menu += unlisted_pages(menu)

        # The unlisted pages are tried even when not selected, so that the
        # page choice in Configure offers only the ones that exist. An empty
        # string marks a page the controller does not have; what an earlier,
        # failed attempt has read is kept.
        chosen = selected_pages(menu, self.entry.options)
        for page in menu:
            if page.descriptor in self._descriptor_xml:
                continue
            if page not in chosen and page.url not in UNLISTED_PAGES:
                continue
            try:
                xml = await client.fetch_page(page.descriptor)
            except XCCPageNotFound:
                _LOGGER.debug("XCC controller has no page %s", page.url)
                xml = ""
            self._descriptor_xml[page.descriptor] = xml
            await asyncio.sleep(0.1)
        menu = [p for p in menu if self._descriptor_xml.get(p.descriptor) != ""]

        descriptor_xml: dict[str, str] = {}
        blocks: list[Block] = []
        for page in selected_pages(menu, self.entry.options):
            xml = self._descriptor_xml[page.descriptor]
            descriptor_xml[page.descriptor] = xml
            for block in blocks_of(page, xml):
                # Conditions as the data page's props are named after parsing
                # (a second circuit's TO-KONSTANTNI is OKRUH1-KONSTANTNI).
                blocks.append(
                    Block(
                        block.data_page,
                        tuple(
                            (qualify_page_prop(prop, block.data_page), value)
                            for prop, value in block.conditions
                        ),
                    )
                )
                self.device_names.setdefault(
                    device_key_of_page(block.data_page), (page.name, page.name_en)
                )

        self.descriptor_parser = XCCDescriptorParser(ignore_visibility=True)
        configs = self.descriptor_parser.parse_descriptor_files(descriptor_xml)
        # DESCRIPTOR_OVERRIDES is the single table of manual metadata fixes
        # (see const.py); every entry replaces what the descriptors say.
        configs.update(DESCRIPTOR_OVERRIDES)
        for prop, names in ENGLISH_NAME_OVERRIDES.items():
            if prop in configs:
                configs[prop] = {**configs[prop], **names}

        self.menu = menu
        self.entity_configs = configs
        self._blocks = blocks
        self._menu_loaded = True
        _LOGGER.info(
            "XCC controller %s: %d menu pages selected, %d entity configurations",
            self.ip_address,
            len(descriptor_xml),
            len(configs),
        )

    def get_entity_type(self, prop: str) -> str:
        """Get the entity type for a given property with smart matching."""
        if not self.entity_configs:
            return "sensor"  # Default to sensor if no descriptors loaded
        config = lookup_with_normalized_fallback(prop, self.entity_configs)
        return config.get("entity_type", "sensor") if config else "sensor"

    def _normalize_property_name(self, prop: str) -> str:
        """Normalize property names for matching."""
        return normalize_property_name(prop)

    def is_writable(self, prop: str) -> bool:
        """Check if a property is writable with smart matching."""
        if not self.entity_configs:
            return False
        config = lookup_with_normalized_fallback(prop, self.entity_configs)
        return bool(config and config.get("writable", False))

    def get_entity_config(self, prop: str) -> dict:
        """Get the full entity configuration for a property with smart matching."""
        return lookup_with_normalized_fallback(prop, self.entity_configs, default={}) or {}
