# XCC Heat Pump Controller for Home Assistant

Home Assistant integration for the XCC controllers of AC Heating heat pumps, including their photovoltaics, hot water and heating circuits. It talks to the controller directly over your local network, without a cloud. [Česky](README_CZ.md)

- Reads the pages your controller uses, taken from its own menu. You can change the choice.
- Shows temperatures, power, states and prices, and lets you change the settings the controller's web interface offers, including weekly schedules and heating curves.
- Reports controller faults and incomplete data as entities you can build alerts on.
- Names everything in English or Czech.

Questions are welcome in [Discussions](https://github.com/pvyleta/xcc-integration/discussions), bugs in [Issues](https://github.com/pvyleta/xcc-integration/issues). What changed between versions is in the [changelog](INTEGRATION_CHANGELOG.md).

Inspired by [xcc-graph](https://github.com/Pdobry/xcc-graph).

## Installation

You need Home Assistant 2024.12 or newer and [HACS](https://hacs.xyz).

1. In HACS, open the menu with three dots, choose **Custom repositories**, and add `https://github.com/pvyleta/xcc-integration` with the category **Integration**.
2. Find **XCC Heat Pump Controller** in HACS, download it and restart Home Assistant.
3. Go to **Settings > Devices & services > Add integration** and choose **XCC Heat Pump Controller**.
4. Enter the controller's IP address, username and password (both are `xcc` unless you changed them).
5. Choose the pages to read. The ones the controller reports in use are already ticked.

To install without HACS, copy `custom_components/xcc` into the `custom_components` folder of your Home Assistant configuration, restart, and continue with step 3.

## Settings

These are under **Configure** on the integration's page.

| Setting | Meaning |
|---|---|
| Scan interval | Seconds between two reads of the controller: 10 to 3600, 120 by default |
| Language | Language of entity names and select options. Entity IDs stay the same, but automations that set a select by its text need the text in the new language |
| Pages to read | Unticking a page removes its entities; ticking it again brings them back under the same IDs |
| Regenerate entity IDs | Renames every entity to its standard `xcc_` ID, once. Meant for old IDs that contain the controller's IP address, but it also replaces entity IDs you chose yourself. Renamed entities start with an empty history |

## Entities

Entity IDs are `xcc_` plus the controller's own name for the value, for example `sensor.xcc_svenku`. Entities are grouped into devices by controller page:

| Device | Examples |
|---|---|
| Heating circuits | Setpoints, heating curve, schedules. The first circuit has plain names, others start with `xcc_okruh<n>_` |
| Room zones | A thermostat (`climate.xcc_mzona<n>`) for each zone run by room temperature, plus setpoints and states of each zone, `xcc_mzona<n>_` |
| Hot water | Temperatures, sanitation, circulation |
| Photovoltaics, PV inverter | Production, battery, export limits, monthly battery charge targets |
| Spot prices | Prices and the settings that use them |
| Auxiliary source | Backup heating |
| System status, heat pump settings | Unit states, sensor corrections, power limits |

Other pages in the controller's menu, such as pool, solar or ventilation, get a device named after their menu entry.

Two entities watch the system itself:

- `binary_sensor.xcc_system_fault` is on when the controller reports a fault. Details are in [Controller system faults](docs/system-faults.md).
- `binary_sensor.xcc_data_incomplete` is on when several reads in a row failed or missed a page.

### Switches the controller hides

The controller has many on/off values that its web interface does not offer, mostly installer settings. They appear as switches that are **disabled by default**. Once enabled they really write to the controller, and nothing documents what they do: a wrong one can stop the heating or harm the equipment. Enable one only if you know its meaning.

## Troubleshooting

| Problem | What to check |
|---|---|
| Cannot connect | The controller's web interface opens in a browser at the same address, from the network Home Assistant is in |
| Invalid username or password | The same login works in the web interface. If the password changes later, Home Assistant asks for the new one |
| A page or its entities are missing | The page is ticked under **Configure**. After enabling something on the controller, reload the integration |
| Timeouts or missed data | The controller serves one connection at a time. Close other programs that read it, or raise the scan interval |

When you report a bug, attach the diagnostic log: turn on **Enable debug logging** on the integration's page, reproduce the problem, and turn it off again. Remove your name and address from it first.

## Development

```bash
git clone https://github.com/pvyleta/xcc-integration
cd xcc-integration
python -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements-dev.txt
pytest tests/
```

For a quick run without Home Assistant, install `tests/requirements-test.txt` instead; the tests that need it are skipped. How the integration works inside is described in [CLAUDE.md](CLAUDE.md).

`tools/capture_pages.py` saves every page of a controller, which helps with a controller or firmware the integration does not handle yet. It needs only Python and changes nothing on the controller:

```bash
python tools/capture_pages.py 192.168.1.100 --out xcc_data/
```

Add `--user` and `--password` if yours are not `xcc`. The files contain the unit name and location set in the controller (`SNAZEV2`, `POCASI-NAZEVMESTA`, `POCASICONFIG-LOKALITA`): blank them before you share the capture.

## License

[MIT](LICENSE)
