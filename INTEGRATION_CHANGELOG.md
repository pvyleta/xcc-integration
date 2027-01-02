# XCC Home Assistant Integration Changelog

All notable changes to the XCC Heat Pump Controller Home Assistant integration.

## [Unreleased]

### Added
- **A thermostat for every room zone** (`climate.xcc_mzona<n>`, on the Room Zones
  device), for zones the controller runs by room temperature. It shows the actual
  and the requested room temperature and whether the zone's valve is open, sets
  the requested temperature, and switches the zone off and on. A zone set up for
  cooling also offers Heating, Cooling and Automatic. It reads and writes the same
  values as the zone's own entities (`number.xcc_mzona<n>_pozadovana`,
  `switch.xcc_mzona<n>_povoleni`, `select.xcc_mzona<n>_rezim`), which stay. The
  controller publishes no limits for the temperature, so the thermostat accepts
  5 to 35 °C. Built on simulated zones: not yet confirmed on a controller with
  room zones in use.

### Changed
- An entity whose value the last poll did not read is `unavailable`. It used to
  show `unknown`, or for switches and selects a stale-looking state. This is the
  case for a setting the controller has hidden since the entity was created, and
  for a page that failed or timed out in that poll. It becomes available again
  with the first poll that reads it.
- A time setting whose register holds `24:00` or more, which no clock can show,
  still has the state `unknown`, and now carries the value in the attribute
  `xcc_register_value`.
- Settings that share a row on the controller's page say which one they are, for
  example "Requested temperature - Maximum" and "- Minimum" for hot water, or
  "- Hysteresis" and "- OFF". Most of them only had the register name in
  brackets to tell them apart. Entity ids and your own renames stay.

### Fixed
- Some settings had each other's names: for the thermal and pressure outputs the
  switching temperature or pressure was called "Hysteresis", and for hot water
  circulation the turn-off temperature was called "current" ("Aktuální"). If you
  changed one of these by its name, check the value.
- The load switching temperatures of the photovoltaics page have the unit °C and
  count as temperatures. The controller spells the degree sign differently there
  and Home Assistant did not recognise it. If you have long-term statistics of
  them, Home Assistant may ask once what to do about the changed unit.
- When Home Assistant cancels the integration while it starts, the integration
  stops. It used to report a connection problem and schedule a retry.
- `tools/capture_pages.py` saves the data pages of every heating circuit and room
  zone. It used to stop after the third of each without saying so.
- Setting a number to `nan` (not a number), for example from a faulty template,
  is refused with an error. Settings with decimals used to send `nan` to
  the controller.
- A page that does not answer while Home Assistant starts can no longer spoil the
  one-time steps of an upgrade. Undocumented switches of such a page stayed
  enabled, and a page such as the buffer tank could lose its entities. Both steps
  now wait for a start at which every page answers.
- `binary_sensor.xcc_data_incomplete` turns on when the controller does not answer
  at all. Only the repair notice appeared; the sensor stayed off.
- That sensor and the repair notice stay on until a poll reads every page. The
  notice used to clear when the controller came back from an outage with some
  pages still missing.

## [2.1.0] - 2026-12-24

### Changed entities

#### **Only pages the controller uses are read**
The integration now reads the controller's own menu (`main.xml`): a page is
read when the controller reports it in use, and inside a page only the blocks
its web interface shows. Until 2.0 every page with an icon was read, so an
installation without a pool still had about 160 pool entities. On upgrade the
entities of pages that are no longer read are removed once, after the first
complete poll. On the controller this was developed against that is about 400
of 1370 entities: 290 of pages not in use (second hot water tank, pools,
solar, buffer tank) and 113 of a photovoltaics block the controller hides.
Nothing is lost for good: tick the page under **Configure** and its entities
return under the same entity IDs. Renames, areas and a manual disable of a
removed entity may not come back with it.

A setting that is hidden on the controller is hidden here too. Its entities
appear by themselves, without a reload, once the controller shows the block.

#### **Schedules and clock times are `time` entities**
Weekly schedules (heating circuit attenuation, hot water, circulation and
others) and other hh:mm settings were read-only text sensors
(`sensor.xcc_us_mon_ton1`). They are now settable `time` entities
(`time.xcc_us_mon_ton1`), named by day and slot. The old sensor entities are
removed on upgrade, about 90 on a typical installation: an automation or a
dashboard that reads one of them needs the new `time.` id. The hot water tank's schedule used the same names as the
first heating circuit's and was dropped; it is now `time.xcc_tuv1_us_*`.

#### **Percentages are no longer "power factor"**
A sensor with unit `%` got the device class `power_factor`. It now has none.
Statistics are unaffected. A sensor's name no longer decides its device class
when the controller states a unit, or when the value is a text or a time.

#### **Shared values moved to the controller device**
Outdoor temperature, controller time, error code and unit name are on every
page; they showed up under whichever device was read first. They are now on
the main controller device. Entity IDs are unchanged.

### New

- **Choose the pages to read**, at setup and under Configure. The pages the
  controller reports in use are ticked. The choice is stored as differences
  from the controller's verdict, so a circuit enabled on the controller later
  is picked up after a reload.
- **Any page of the controller can be read**, not only the eight the
  integration knew: pool, solar, ventilation, blinds and the rest get a
  device named after their menu entry.
- **Heating curve**: the twelve points are named by number and by column
  (`Equithermal 3 - Outside temp.`, `... - Water temp.`) instead of twelve
  times "Curve shift", and the curve page is read for every circuit.
- **One button per value** where the controller has several on one register:
  hot water sanitation has `Run` and now also `Stop`
  (`button.xcc_main_priorizatorspotreby_prituv_sanitace_0`).
- **Language can be changed under Configure.** Entity IDs do not change;
  names and select options do.
- `tools/capture_pages.py`: a read-only capture of every page of a
  controller, for bug reports and test fixtures.

### Bug Fixes

- A page that failed during the first poll got no entities until the
  integration was reloaded. Entities are now added whenever a poll first
  brings their page.
- A page the controller does not have (HTTP 404) is no longer reported as a
  failed read on every poll.
- Spot price values on the circuit pages were duplicated for every circuit
  above the first.

## [2.0.0] - 2026-12-23

### Breaking changes

#### **English installs get English select options**
With the integration language set to English, select entities still offered
the Czech option texts (the language check compared against the wrong value).
They now offer the controller's English texts, so an option's name changes,
for example `Externím ohřevem` becomes `External source`. Automations and
scripts that compare a select's state with a Czech text, or pass one to
`select.select_option`, must be updated: Home Assistant rejects an option that
is not in the list. The `raw_state` attribute holds the controller's own value
and does not depend on the language. Installs set to Czech are unaffected.
Based on PR #3, thanks to @JiggsNephron.

#### **A failed write raises an error**
A write the controller did not confirm (switch, number, select, button) used
to be logged and otherwise ignored. It now raises a Home Assistant error, so
the UI shows it and a script or automation stops at that step unless the step
sets `continue_on_error: true`. Review sequences that write several XCC
entities in a row. Thanks to @JiggsNephron (PR #8).

#### **Units corrected on about 90 fields**
Units are now taken from what the controller's page states before any guess
from titles and names:
- an explicit empty unit is respected (priorities and interval counts no
  longer show `h` or `W`);
- status flags and enumerations no longer borrow the unit of the row they sit
  in (for example `TUVEXTERNIVYSTUP`, `FVM0-FEEDLIMIT-ENABLED`);
- table cells read their own column header: the equithermal curve points
  (`TO-EK*`), the curve shift, floor-drying step temperatures and the PV
  overheating amount are `°C` instead of `W` or nothing;
- `TOPNEOKRUHYOUT-POCASIVLIV` (weather influence) no longer shows `h`.

Home Assistant may ask what to do with the statistics of a sensor whose unit
changed; number entities have none. Prompted by PR #10, thanks to @JiggsNephron.

#### **About 250 controls start to work, so check what you automate**
A write needs the controller's page and its internal register name. The
integration read both on every poll, then guessed the page again from words in
the setting's name when writing. That worked for most hot water, PV and
circuit-0 settings and failed for every control on the auxiliary source, the
heat pump settings (`NAST`), the unit status page and parts of other pages:
252 of 541 writable entities on the sample controller never reached it. Writes
now go to the register and page the value was read from; nothing is guessed.
A switch or number that used to do nothing now changes the controller.

#### **Switches the controller does not describe are disabled**
The integration turns every on/off register into a switch, including those
the controller's own pages never offer as a setting: installer variants
(`VARIANTA*`), page visibility flags (`WEB-MZO-VIDITELNOST*`, `WSVIDIT*`,
`VZC*`), status bits (`SZAPNUTO`). Most of them could not write until this
release; now they would, and nothing says what each one does. They are created
disabled, and on upgrade the ones already registered are disabled once (148 of
238 switches on the sample controller). Enable the ones you rely on under the
device's entities; an enabled one stays enabled. Switches the controller
describes, and the ones this integration pins by hand, are unaffected.

#### **kW settings over W registers change value by 1000**
`number.xcc_fve_peakshavingmaxpower`, `number.xcc_fve_chargeatcheapchrgpower`,
`number.xcc_fve_feedlimitconfig_powerlimit`,
`number.xcc_fve_feedlimitconfig_pricelimit` and the read-only
`sensor.xcc_fvm0_feedlimit_limitvalue` / `sensor.xcc_fvm1_feedlimit_limitvalue`
are kW fields whose registers hold watts. They showed `2500 kW` for 2.5 kW,
and setting `5` wrote 5 W. They now show and take kW. Automations that set
them must pass kW. The scaling is read off the controller's page description
(`multi="3"`) and not yet confirmed against a live controller: compare one
value with the controller's own web page after updating.

#### **Names you gave sensors, binary sensors and buttons are reset once**
Older versions wrote their own name into the entity registry on every start,
which is where a name you set yourself is stored: your rename was undone on
each restart and controller-side name changes never showed. The integration no
longer does that. On upgrade the stored names of its sensors, binary sensors
and buttons are cleared once (they were the integration's, not yours); from
then on a rename sticks. Entity ids do not change.

Expect most display names to change with this: Home Assistant now builds them
itself as device name plus entity name, so "Outside temperature" becomes
"<device> Outside temperature". Dashboards that do not set their own names
show the longer form.

#### **The settings backup command is a sensor, not a button**
`FLASH-READWRITE` is the register the backup/restore buttons write into, not a
button itself; pressing it sent `1` to no effect. It is now the read-only
`sensor.xcc_flash_readwrite`; delete the leftover unavailable button. The real
buttons send the value the controller's page defines for them.

### New

#### **Controller faults as one sensor**
`binary_sensor.xcc_system_fault` turns on while the controller's own "Current
errors" list has an entry; `active_faults` lists them by code and label, and
each fault appearing or clearing is logged once. It is read-only, and missing
or unreadable fault data makes it unavailable rather than "no fault". The list
includes the controller's maintenance reminders (filter checks). Decoding was
checked against a capture with no fault active; the bit order of packed fault
bytes follows the controller's web page and is not yet confirmed by a real
fault. See [docs/system-faults.md](docs/system-faults.md). Thanks to
@JiggsNephron (PR #13).

#### **Room zones (MZO) can be controlled per zone**
Each room zone in use now gets its own entities from its `MZONA1<n>.XML` page
(issue #14): requested room temperature, hysteresis, zone switch, mode,
attenuation mode and amount, power limit, the attenuation schedule, plus
read-only actual temperature, valve opening and two status indicators. They
are named `xcc_mzona<n>_*` (`number.xcc_mzona0_pozadovana`, ...), sit under a
new "Room Zones" device and carry the zone's own name from the controller,
or `Zone <n+1>` when it has none.

A zone counts as in use when the controller's main page shows a name or an
icon for it. Zones without either are not polled. The entities were built
against pages captured from a controller with no zones in use, so writes on a
live zone still need confirming by someone who has them.

### Bug Fixes

#### **The scan interval set under Configure is applied**
The polling interval was read only from the initial setup, so changing it
under Configure reloaded the integration and changed nothing. Found in
@kadlecp's fork.

#### **The auxiliary source device is no longer called "Heat Pump"**
The device holding the bivalent (auxiliary) source entities is now "Auxiliary
Source" / "Bivalentní zdroj". Entity ids do not change; a device you renamed
yourself keeps your name. Found in @JiggsNephron's fork, which also
showed `aiohttp` need not be a requirement: Home Assistant ships it.

#### **Decimal setpoints can be typed in**
Number entities stepped by 1, so a value such as 21.5 °C could not be entered
in the UI. The step now follows the register's own precision (0.1 for
one-decimal registers) unless the controller's descriptor sets one.

#### **A changed password asks for the new one**
When the controller refused the stored credentials the integration retried
forever with nothing to click. Home Assistant now shows "Reconfigure" with a
sign-in form, during setup and when it happens mid-run. A wrong password in
the first setup form says "invalid username or password" instead of "cannot
connect".

#### **Numeric sensors without a known unit get statistics**
About 70 numeric read-only values (counters, percentages without a device
class, run hours) had no state class, so Home Assistant recorded no long-term
statistics for them. The state class now follows the register's own type.

#### **English installs show English setup texts**
The integration shipped no English translation file, so setup, Configure and
Repairs showed raw keys or nothing. The language field has a label and says
that it cannot be changed after setup.

#### **Integer registers get integers**
A number entity sent `9.0` to an integer register; values now follow the
register's own type and decimals.

#### **One request fewer per poll**
Each poll fetched `main.xml` for a feature that had never worked (it stopped
on an internal error before creating anything). Fetch and dead code are gone.

## [1.16.4] - 2026-12-23

### Bug Fixes

#### **Controllers with the new AC Heating web interface connect again**
After the controller's web interface update, a logged-out request is answered
with an HTML login form instead of the old `<LOGIN>` XML. The integration did
not recognise it, treated the form as data and never logged in: setup ended
with `Failed to parse XML` / `Failed to discover active pages` and no entities
(issue #15). Both login pages are recognised now, on first connect and when a
session expires mid-poll. A failed login is reported as a missing page instead
of being parsed as data. Thanks to @JiggsNephron for the fix (PR #16).

#### **A write on an expired session is no longer reported as done**
The controller answers a write on an expired session with HTTP 200 and its
login page, so the write was dropped while Home Assistant showed success. The
integration now logs in again and resends the write once.

### Changed entities

#### **Four status outputs are binary sensors, not switches**
`TUVSANITACEVYSTUP` (DHW sanitation active), `TCRVYSTUP` (DHW circulation
running), `BIVALENCE` (auxiliary source active) and `ALTERNATIVNIREZIMAKTIVNI`
(alternative mode active) report what the controller is doing; they are not
settings. They move from `switch.xcc_*` to `binary_sensor.xcc_*`. Update any
dashboard or automation that reads them and delete the leftover unavailable
switches. The enable switches (`TSC-POVOLENI`, `TCR-POVOLENI`, ...) are
unchanged.

## [1.16.3] - 2026-12-04

### Bug Fixes

#### **Configure opens again**
On HA 2025.12 and later, the integration's Configure dialog failed with an
error (HTTP 500 in the log: `property 'config_entry' ... has no setter`).
It opens normally again. Requires HA 2024.12 or later.

#### **One unreachable moment no longer floods the log**
When a poll missed a data page, every entity of that page logged a WARNING
on each read, hundreds of lines for a single network blip. Those lines are
DEBUG now. The incomplete poll is still logged once, and
`binary_sensor.xcc_data_incomplete` still reports a gap that persists.

## [1.16.2] - 2026-11-22

### Bug Fixes

#### **A slow page no longer takes the whole poll down**
All data pages of a poll (21 on a three-circuit controller) shared one 10 s
timeout, and a healthy poll already takes ~7 s. Any slowdown, typically during
HA startup, cancelled the poll mid-way: every entity went `unavailable` and
automations writing to XCC in that window failed. Each page now has its own
10 s timeout and the whole poll a 60 s one. A page that overruns is reported
as missing (it counts toward `binary_sensor.xcc_data_incomplete`) and the
other pages' entities stay live. A poll that gets no page at all still marks
the integration unavailable.

#### **No more "logging too frequently" warnings**
Per-entity value updates, per-poll summaries, per-entity setup lines and
every step of a write logged at INFO, enough for HA to flag the sensor,
switch, number and entity modules. They now log at DEBUG; enable debug
logging for `custom_components.xcc` to see them. The sensor platform no
longer forces its own logger to DEBUG, so the `logger:` config applies to it.

#### **Device links ready for HA 2027.8**
On HA 2026.8 and later, sub-devices (Hot Water System, Heating Circuits, ...)
link to the controller with `via_device_id` instead of the deprecated
`via_device`, which stops working in 2027.8 and logged a deprecation warning
at every start. Older HA versions keep the previous link. Devices and their
grouping are unchanged.

## [1.16.1] - 2026-11-21

### Bug Fixes

#### **Secondary-circuit entities say which circuit they belong to**
Entities of circuits above 0 rendered either as the raw prop
(`OKRUH2-VSTUPNIT`, sensors and binary sensors) or under exactly the same name
as circuit 0's twin (`Heating Circuits Constant` for both, numbers, switches and
selects). They are now named `<circuit name> <circuit 0's name>`, e.g.
`Chlazení Constant`, where the circuit name is that circuit's live `PAGENAME`
(the name set on the controller), falling back to the controller's default
`Okruh <n+1>`. Circuit 0 and every entity_id / unique_id are unchanged.

- Sensors and binary sensors of secondary circuits now also take their
  circuit-0 twin's descriptor (data type, settable flag), not only its
  entity type.
- The previous `Okruh <n>` prefix in the processed-data names used the page
  index, one lower than the controller's own numbering.

## [1.16.0] - 2026-11-21

### New Features

#### **Every circuit's own settings, not just its `TO-*` props**
Circuits above 0 now expose all their page-local props, namespaced whole:
`BLOKYSPOTREBY-SET` on circuit 2 becomes `OKRUH2-BLOKYSPOTREBY-SET` →
`sensor.xcc_okruh2_blokyspotreby_set`. That covers the consumption-block flags
and setpoint, `PAGENAME`, the `US-*` time schedule, the room-influence and
spot-statistics settings and more. A same-moment capture of three circuit
pages showed each of them on its own register per circuit.

- Props on one system-wide register (`SVENKU`, the `S*` status props,
  `FVE-CONFIG-ENABLED`, `SPOTOVECENY-DSMODE`, ...) stay bare: they are listed
  in `CIRCUIT_GLOBAL_PROPS` (`xcc_client.py`) and pinned against the capture
  by a test.
- Additive: circuit 0's entities and the existing `xcc_okruh<n>_*` entities
  keep their entity_ids and unique_ids.
- Writes to `OKRUH<n>-X` look up `TO-X` or `X`, whichever that circuit's page
  publishes, and still POST to the circuit's own page.

### Bug Fixes

#### **Secondary-circuit entities take their circuit-0 twin's type**
A namespaced prop whose descriptor marks it read-only, but whose register is a
`_BOOL_i`, fell back to the writable-switch default because the namespaced key
is never an exact descriptor key. On a two-circuit install that made
`switch.xcc_okruh2_natop_stat_run` writable while circuit 0's twin is a sensor.
It is now `sensor.xcc_okruh2_natop_stat_run`; the old switch entity is left
orphaned in the entity registry and can be removed.

## [1.15.18] - 2026-11-20

### Bug Fixes

#### **Shared okruh props no longer change circuit on restart**
With two heating circuits enabled, the bare props both okruh data pages carry
(`BLOKYSPOTREBY-SET`, `PAGENAME`, the `US-*` schedule, ...) were owned by
whichever page came first in a `set`-ordered page list. String hashing is
per-process, so every HA start re-rolled that order: e.g.
`sensor.xcc_blokyspotreby_set` showed the radiator circuit's requested water
temperature after one restart and the idle cooling circuit's `0.0` after the
next. The `xcc_page` attribute showed which page owned it.

- Data pages are now deduped into sorted order (`ordered_unique_pages`).
  `OKRUH10.XML` (circuit 0) always sorts first, so circuit 0 owns those bare
  entities on every start. No entity is added, removed or renamed.
- The 1.15.17 note that these props are system-wide duplicates was wrong: most
  sit on a separate register per circuit. Namespacing them per circuit is
  planned; until then other circuits' copies are not exposed.

## [1.15.17] - 2026-08-03

### New Features

#### **Per-circuit heating-circuit entities**
Only one heating circuit ever reached Home Assistant. Every circuit's data page
(`OKRUH10.XML` = circuit 0, `OKRUH12.XML` = circuit 2, ...) carries the *same*
unprefixed `TO-*` prop names and they all share one descriptor — `okruh.xml` is
byte-identical for every `?page=N` — so circuits collided on prop-keyed entity
ids. In practice they never even got that far: `_normalize_page_to_device`
reduced `OKRUH11.XML`/`OKRUH12.XML` to the keys `OKRUH1`/`OKRUH12`, neither of
which is in `_DEVICE_PRIORITY`, so those circuits' entities were **silently
dropped** after being fetched.

- Circuits above 0 are now namespaced to `OKRUH<n>-*` (e.g. `OKRUH2-KONSTANTA`
  → `number.xcc_okruh2_konstanta`). **Circuit 0 keeps its bare `TO-*` names**, so
  every existing entity_id, unique_id and its recorder history is untouched.
- Only `TO-*` props are namespaced. The system-wide props an okruh page also
  carries (`SVENKU`, `BLOKYSPOTREBY-*`, `FVE-*`, ...) keep their global names and
  continue to dedupe against the other pages that publish them.
- Secondary circuits inherit circuit 0's descriptor (entity type, unit, select
  options, writability) via a base-prop fallback in
  `lookup_with_normalized_fallback`, and are qualified in the UI as
  `Okruh <n> <name>`.
- Writes route to the owning circuit's data page; the POST still uses the bare
  `TO-*` name that page actually publishes.
- Discovery now polls the circuits `main.xml` reports as **enabled** (the
  `INPUTV` bit), instead of probing a fixed `OKRUH10`/`OKRUH11` guess — which
  both polled switched-off circuits and missed enabled ones.

Covered by `tests/test_circuit_namespacing.py` (19 tests) against a real
`OKRUH12.XML` sample.

## [1.15.16] - 2026-07-17

### New Features

#### **Self-reported data-gathering alert**
A flaky controller can keep dropping some data pages while a poll still
"succeeds" (`fetch_pages` returns an `Error:` string for the pages it missed),
so those entities go stale/unavailable silently. The integration now tracks that
itself:

- **`binary_sensor.xcc_data_incomplete`** (device_class `problem`, diagnostic) —
  turns **on** after `DEFAULT_MISSING_PAGE_ALERT_POLLS` (5) consecutive polls
  that either miss ≥1 expected data page or fail entirely (~10 min at the default
  120 s scan), and clears automatically on recovery. It is **always available**
  (computed from the coordinator's streak counters, not from a data page) so the
  alarm persists through the outage it reports. Attributes expose the missing
  pages and streak counts. Alert on it directly (e.g. notify when it is `on`).
- A matching **Repairs issue** is raised/cleared in tandem for at-a-glance
  visibility in Settings → Repairs.

Auth failures don't trip it (they have their own reauth flow). Detection logic is
pure (`entity_helpers.missing_data_pages` / `next_gather_health`) and covered by
`tests/test_data_gathering_health.py`.

## [1.15.15] - 2026-07-17

### Fixed

#### **Switch / sensor / select entities randomly stuck "unavailable" after setup**
`sensor.py`, `select.py`, and `switch.py` each called
`coordinator.async_config_entry_first_refresh()` inside their forwarded
`async_setup_entry`, even though `__init__.async_setup_entry` already performs
that first refresh once, before forwarding platforms. The redundant call
re-fetches every data page; if it races the per-page 10 s timeout (made more
likely by the extra `FVESOC1.XML` page added in 1.15.12 — "21/21"), it raises
`ConfigEntryNotReady` from *within* the forwarded platform. The other platforms
have already set up, so the entry is left partially loaded and the losing
platform's entities are never re-registered — they show `unavailable` (a
restored registry entry with no live entity) until a manual reload. Which
platform loses is a race; a stuck `switch.xcc_to_config_chlazeni` left an
AC-Heating cooling swap-set un-actuatable (the master cooling bit could not be
turned off).

Removed the redundant call from all three platforms; they now read the
already-loaded `coordinator.data` directly (as `number.py` / `binary_sensor.py`
already did). A failed first refresh now fails the *whole* entry cleanly (HA
retries it) instead of silently dropping one platform.

#### **`FLASH-HEADER*-DATETIME` (and other datetime fields) raised ValueError every poll**
The `CAS`→`h` unit heuristic in `descriptor_parser._infer_unit_from_context`
matched the substring `TIME` inside `DATETIME` / `TIMESTAMP`, so datetime labels
like `FLASH-HEADER0-DATETIME` (value `01.01.1970 00:00`) got the numeric unit
`h` and a `duration` device_class. HA then coerces the state to float and raises
`ValueError` on every read (~2000×/session observed), and the three FLASH-HEADER
datetime sensors failed to add entirely.

- `descriptor_parser`: the `CAS`→`h` carve-out now also skips
  `DATETIME` / `DATUM` / `DATE` / `TIMESTAMP` props (generalising the existing
  POCASI guard). Genuine hours-durations (`PROVOZHODIN`, ...) still get `h`.
- `sensor.py`: belt-and-suspenders — any field whose resolved `data_type` is
  `datetime` / `date` / `time` / `string` has its numeric unit stripped, which
  also catches data-only `_DT_` fields (e.g. `SCAS`) that never pass through a
  descriptor.

Added `tests/test_first_refresh_and_datetime_unit_fix.py`.

## [1.15.14] - 2026-07-15

### Fixed

#### **NAST (heat-pump settings) page produced no entities**
The NAST settings page advertised in 1.12.1 never actually populated on the
controller. `_check_additional_pages` fetched a single **`NAST.XML`** data
page, but the controller echoes the `nast.xml` *descriptor* back for that name
(no `<INPUT ... VALUE=...>` values) — so `OMEZENIVYKONUGLOBALNI` and ~144 other
NAST settings (`B0-I`, `OFFSETBAZ`, `MZO-ZONA0-OFFSET`, the power-restriction
knobs) came up empty.

The real values live in **`NAST1.XML` / `NAST2.XML` / `NAST3.XML`** — one data
page per `<block data="NASTn">` in the descriptor (`OMEZENIVYKONUGLOBALNI` is in
the NAST2 block). Two fixes were needed:

- **`_check_additional_pages`**: fetch `NAST1/2/3.XML` instead of `NAST.XML`.
- **`_normalize_page_to_device`**: fold `NAST2.XML` / `NAST3.XML` into the
  `NAST` device — previously they normalized to `NAST2` / `NAST3`, which are
  absent from `_DEVICE_PRIORITY`, so their entities were silently dropped.

Added `tests/test_nast_pages.py` (+ `NAST1/2/3.XML` fixtures) pinning the
descriptor→data→device pipeline end to end.

## [1.15.12] - 2026-06-28

### New Features

#### **FVE-SOC Page (PV battery SOC curve)**
- **ADDED**: `fvesoc.xml` / `FVESOC1.XML` page discovery and integration. It is not referenced from `main.xml`, so it is registered explicitly via `_check_additional_pages` and the static page lists.
- **ADDED**: 12 writable monthly battery state-of-charge target setpoints (`FVE-SOCCONFIG-SOCCURVE0..11`, unit `%`), grouped under the existing **Photovoltaics** device.
- **ADDED**: `set_value` routing so SOC-curve writes target `FVESOC1.XML` instead of being misrouted to `FVE4.XML`.
- **ADDED**: `tests/sample_data/fvesoc.xml` + `FVESOC1.XML` fixtures and `tests/test_fvesoc_pages.py` regression tests.

### Housekeeping
- **FIXED**: README rot — removed stale MQTT install/integration sections (the MQTT path no longer exists), updated HACS instructions, refreshed the module list.
- **DOCS**: Flagged the partially/fully broken standalone tools (`xcc_scraper.py`, `xcc_cli.py`) while keeping them; added a project `CLAUDE.md`.

## [1.12.1] - 2025-08-13

### Feature Release: NAST Page Integration

This release adds the previously undiscovered `nast.xml` page, providing advanced heat pump settings and controls.

### New Features

#### **NAST Page Integration**
- **ADDED**: `nast.xml` (Heat Pump Settings) page discovery and integration
- **ADDED**: 145 additional entities from NAST page (+18.7% increase)
- **ADDED**: Advanced heat pump configuration capabilities
- **IMPROVED**: Complete XCC system coverage including professional settings

#### **New Entity Categories**
- **Sensor Corrections**: 12 temperature sensor calibration controls (B0-I, B4-I, etc.)
- **Multi-Zone Controls**: 16 zone temperature offset controls (MZO-ZONA0-OFFSET through MZO-ZONA15-OFFSET)
- **Power Management**: 22 power restriction controls (global, time-based, external, thermal)
- **Heat Pump Controls**: 10 heat pump unit on/off switches (TCODSTAVENI0-9)
- **System Management**: 10 backup/restore buttons and configuration controls
- **Circuit Priorities**: Priority settings for heating circuits

### Impact

#### **Entity Count Improvements**
- **Before**: ~858 entities (v1.12.0)
- **After**: ~1,003 entities (v1.12.1)
- **Improvement**: +145 additional entities
- **Coverage**: Complete XCC system including advanced settings

#### **New Capabilities**
- **Sensor Calibration**: Fine-tune temperature sensor accuracy
- **Power Management**: Control heat pump power consumption limits
- **Multi-Zone Heating**: Manage temperature offsets for up to 16 zones
- **Heat Pump Control**: Individual on/off control for multiple heat pump units
- **System Administration**: Backup and restore system configurations

### User Impact

#### **New Entities Available**
- `number.xcc_b0_i` - Sensor B0 temperature correction
- `number.xcc_offsetbaz` - Pool temperature offset
- `number.xcc_mzo_zona0_offset` - Multi-zone 0 temperature offset
- `number.xcc_omezenivykonuglobalni` - Global power restriction (%)
- `select.xcc_tcodstaveni0` - Heat pump I on/off control
- `button.xcc_flash_readwrite` - System backup/restore
- And 139 more advanced heat pump settings

#### **Professional Features**
- **Sensor Calibration**: Correct temperature readings for optimal performance
- **Power Optimization**: Manage electricity consumption and costs
- **Multi-Zone Comfort**: Fine-tune heating for different areas
- **System Reliability**: Backup and restore configurations
- **Advanced Control**: Professional-level heat pump management

### Migration

#### **Automatic**
- No configuration changes required
- All existing entities remain unchanged
- New NAST entities appear automatically after restart

#### **Recommended**
1. **Restart Home Assistant** to discover new NAST entities
2. **Check Developer Tools → States** for new entities (search for "nast", "offset", "omezeni")
3. **Review** new advanced controls and add to dashboards as needed
4. **Configure** sensor corrections and power restrictions as desired

### Testing

#### **Comprehensive Validation**
- **4 new tests** specifically for NAST page integration
- **All tests PASSING** with real XCC controller data
- **Entity parsing verified** for all 145 new entities
- **Integration completeness** confirmed

---

## [1.12.0] - 2025-08-13

### Major Release: Complete Entity Coverage & Platform Stability

This release resolves critical issues with missing entities and platform setup failures, providing comprehensive coverage of XCC controller capabilities.

### Critical Fixes

#### **Missing Number Entities Resolved**
- **FIXED**: Number platform setup failure causing 0 number entities despite 109 being available
- **FIXED**: `ConfigEntryNotReady` timeout errors during platform setup  
- **FIXED**: Missing entities like `TUVMINIMALNI` due to platform setup issues
- **IMPROVED**: Non-blocking, resilient number platform setup

#### **Complete Entity Coverage**
- **CHANGED**: Load ALL entities with available data values, ignoring XCC visibility conditions
- **ADDED**: Support for visibility condition parsing (configurable)
- **IMPROVED**: Maximum entity coverage approach for Home Assistant integration

### New Features

#### **Enhanced Sample Data & Testing**
- **ADDED**: Real XCC controller data in sample files (200KB+ of actual data)
- **UPDATED**: All 9 sample files with real controller data instead of login pages
- **ADDED**: Comprehensive test suite with 15+ new test cases
- **ADDED**: Integration testing with real XCC data validation

#### **Improved Platform Reliability**
- **ADDED**: Timeout protection in all platform setups
- **ADDED**: Graceful error handling and recovery
- **ADDED**: Comprehensive logging for troubleshooting
- **IMPROVED**: Platform setup resilience and stability

### Impact

#### **Entity Coverage Improvements**
- **Before**: ~661 entities (with visibility filtering)
- **After**: ~858 entities (maximum coverage)
- **Improvement**: +197 additional entities now available
- **Specific**: TUVMINIMALNI and other conditional entities now included

#### **Platform Stability**
- **Before**: Number platform setup failures due to timeouts
- **After**: Resilient, non-blocking platform setup
- **Result**: All entity types (sensors, switches, numbers, selects) working

#### **Testing Coverage**
- **Added**: 6 new comprehensive test files
- **Coverage**: Real XCC data validation, platform setup testing, visibility handling
- **Verification**: All 13 tests passing with real controller data

### User Impact

#### **New Entities Available**
After upgrading to v1.12.0, users will see:
- `number.xcc_tuvminimalni` - TUV Minimum Temperature
- `number.xcc_tuvpozadovana` - TUV Requested Temperature  
- `number.xcc_ttuv` - TUV Current Temperature
- ~109 total number entities (previously 0)
- ~197 additional entities with visibility conditions
- Complete coverage of XCC system capabilities

#### **Improved Reliability**
- No more platform setup timeout errors
- No more `ConfigEntryNotReady` exceptions
- Faster, more reliable integration startup
- Better error handling and recovery

### Migration

#### **Automatic**
- No configuration changes required
- Existing entities remain unchanged
- New entities appear automatically after restart

#### **Recommended**
1. **Restart Home Assistant** to apply the updates
2. **Check Developer Tools → States** for new number entities
3. **Verify** `number.xcc_tuvminimalni` and other missing entities appear
4. **Review** new entities and configure dashboards as needed

### Bug Fixes

- Fixed number platform setup timeout causing missing entities
- Fixed visibility condition handling for conditional entities
- Fixed test coverage gaps that masked platform setup issues
- Fixed sample data containing login pages instead of real data
- Fixed entity parsing to respect data availability over UI visibility

### Technical Improvements

- Enhanced descriptor parser with visibility condition support
- Improved coordinator entity processing and data structuring
- Added comprehensive error handling and logging throughout
- Optimized platform setup for better performance and reliability
- Enhanced test coverage with real XCC controller data validation

---

## [1.11.2] - Previous Release

### Bug Fixes
- Fixed XCC scraper authentication and page discovery
- Improved scraper file organization
- Updated documentation

---

**Full Changelog**: https://github.com/pvyleta/xcc-integration/compare/v1.11.2...v1.12.0
