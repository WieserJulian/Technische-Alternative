# Technische Alternative BL-NET for Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/)
[![Validate](https://github.com/WieserJulian/-HA-Technische-Alternative/actions/workflows/validate.yml/badge.svg)](https://github.com/WieserJulian/-HA-Technische-Alternative/actions/workflows/validate.yml)
[![Tests](https://github.com/WieserJulian/-HA-Technische-Alternative/actions/workflows/tests.yml/badge.svg)](https://github.com/WieserJulian/-HA-Technische-Alternative/actions/workflows/tests.yml)
![Version](https://img.shields.io/badge/version-0.2.0-blue.svg)

Custom integration (domain `ta_blnet`) for the **Technische Alternative BL-NET** (Bootloader-NET).
The BL-NET has no API, so the integration reads and writes the same web pages you see in the BL-NET
browser interface. Everything is **local** (HTTP in your LAN, no cloud).

It is developed and tested against a **UVR1611** controller behind a **BL-NET V2.19**, plus a CAN monitor
(CAN_MON) on the same CAN bus.

- [Features](#features)
- [Installation](#installation)
- [Setup](#setup)
- [Devices and entities](#devices-and-entities)
- [Controller menu to Home Assistant](#controller-menu-to-home-assistant)
- [How to control things](#how-to-control-things)
- [Examples](#examples)
- [Buttons](#buttons)
- [Troubleshooting](#troubleshooting)
- [How it works](#how-it-works)
- [Development](#development)

## Features

| You can... | How |
|------------|-----|
| See all inputs (temperatures, flow, ...) | `sensor`, one per used input, named `E1 TKollektor1` ... |
| See all outputs (pumps, mixer, analog) | `binary_sensor` / `sensor`, named `A1 Pumpe-Solar1` ... |
| Switch output modes | `select`: `AUTO` / `EIN` / `AUS` (mixer and analog: `AUTO` / `HAND`) |
| See live function values | Solar collector temperature, heat meter power, heating circuit room temperature, ... |
| Change controller settings | `select` entities for setpoints, operating mode, time programs, clock, ... |
| See the CAN monitor | Room temperature etc. of other CAN nodes |
| Re-read or re-scan the controller | Two buttons, see [Buttons](#buttons) |
| Download diagnostics | Settings, Devices & services, three dots, Download diagnostics (password is redacted) |

> **Warning: you are changing the settings of a real heating controller.**
> Every `select` with the category *Configuration* writes straight into the UVR1611, exactly like the
> `‹›` button in the BL-NET web page. A wrong setpoint, a wrong time program or a wrong function
> parameter can make your heating, solar or boiler behave badly (or not at all).
> Change only what you understand, write down the old value first, and do not put parameter
> selects into automations that run often. Use at your own risk.

Deliberately **not** available (see [Safety exclusions](#safety-exclusions)): factory reset, controller
firmware/operating system, backup load/save, "alle Def. loeschen" and other data-management actions.

## Installation

### HACS (custom repository)

1. Open **HACS** in Home Assistant.
2. Three dots (top right), **Custom repositories**.
3. Repository: `https://github.com/WieserJulian/-HA-Technische-Alternative`, Type: **Integration**, **Add**.
4. Search for **Technische Alternative BL-NET** in HACS, open it, **Download**.
5. **Restart Home Assistant.**
6. Continue with [Setup](#setup).

### Manual

1. Copy the folder `custom_components/ta_blnet` of this repository to `<your HA config>/custom_components/ta_blnet`.
2. Restart Home Assistant.

Requires Home Assistant 2025.1.0 or newer. No extra Python packages are needed.

## Setup

**Settings, Devices & services, Add integration, "Technische Alternative BL-NET".**

| Field | Value |
|-------|-------|
| Host | IP address of the BL-NET, e.g. `192.168.1.151` |
| Expert password | Password of the **Experte** user of the BL-NET (max. 8 characters) |

Before you press *Submit*, **log out of the BL-NET web page** in your browser (the BL-NET allows only
one login at a time, see [Troubleshooting](#troubleshooting)).

### What happens on the first start

1. Entities for all **inputs and outputs** (and the CAN monitor) appear **immediately**.
2. In the background the integration **crawls the controller menu**: about 130 pages and roughly 456
   settings. The BL-NET is slow (about 0.6 s per request), so this takes **about 2 minutes**.
3. When the scan is done, the integration **reloads itself automatically**, and all other entities
   (function values, settings, time programs, clock, network, ...) appear.
4. The result is stored, so later restarts are fast and do not scan again. Use the button
   [Rescan controller](#buttons) after you change the controller's configuration (new function, new input).

Just wait a few minutes after adding the integration. Nothing is broken if only the inputs/outputs are
there for a while.

### Options (polling intervals)

**Settings, Devices & services, Technische Alternative BL-NET, Configure.**

| Option | Default | Allowed | Meaning |
|--------|---------|---------|---------|
| Update interval for measured values | 60 s | 30 to 3600 s | Inputs, outputs, clock and live function values |
| Update interval for parameters | 30 min | 5 to 1440 min | Settings, time programs, network, messages, ... |

Every poll blocks the BL-NET web login for a moment, so do not go lower than you need.
Saving the options reloads the integration.

### Re-authentication and reconfigure

- **Password changed?** Home Assistant shows a *Re-authenticate* notification. Enter the new expert password.
- **New IP address or password?** Three dots on the integration entry, **Reconfigure**.

## Devices and entities

### Devices

| Device | Example | Contains |
|--------|---------|----------|
| **Node device** | `UVR1611 (CAN 1)` | Inputs, outputs, output modes, clock, version, network, messages, input/output parameters, the two buttons |
| **Function device** (one per configured function) | `FBHEIZ. (Heizkreisreg.)`, `Solar W1 (Solarregelung)`, `WMZ SOLAR (Waermemengenz.)` | Everything of that function: live values, settings, status, in/out variables, service menu, its time programs |
| **CAN monitor** | `CAN_MON (CAN 2)` | Values of the monitor page (e.g. room temperature) |

The function device name is the name you gave the function in the controller (`BEZ.`) plus the function
type. Function devices are linked to the node device ("connected via").

### Naming scheme

- Inputs and outputs follow the controller numbering: `E<n>` for inputs, `A<n>` for outputs
  (`E1 TKollektor1`, `A1 Pumpe-Solar1`, `A10 Misch.Hzkr`). Output mode selects get the suffix `mode`.
- All other entities are named **section + label** as shown on the controller page,
  e.g. page `HEIZKREISREG.`, section `RAUMTEMPERATUR:`, label `Traum.IST` gives the name
  `Raumtemperatur Traum.IST`. Items on sub pages get the page title in front
  (`Funktionsstatus Freigabe Pumpe`).

### Real entity ids

| Entity | What it is |
|--------|------------|
| `sensor.uvr1611_can_1_e1_tkollektor1` | Input 1, collector temperature (`°C`) |
| `sensor.uvr1611_can_1_e15_durchfl_sol` | Input 15, solar flow (`l/h`) |
| `binary_sensor.uvr1611_can_1_a1_pumpe_solar1` | Output 1 on/off |
| `select.uvr1611_can_1_a1_pumpe_solar1_mode` | Output 1 mode `AUTO` / `EIN` / `AUS` |
| `sensor.uvr1611_can_1_a10_misch_hzkr` | Mixer output state (`AUF` / `ZU` / `AUS`) |
| `sensor.can_mon_can_2_e1_raumtemp` | CAN monitor room temperature |
| `sensor.fbheiz_heizkreisreg_raumtemperatur_traum_ist` | Heating circuit actual room temperature |
| `select.fbheiz_heizkreisreg_raumtemperatur_traum_normal` | Heating circuit room setpoint NORMAL |
| `select.fbheiz_heizkreisreg_betrieb` | Heating circuit operating mode |
| `select.fbheiz_heizkreisreg_zeitprog_beginn_1` | Time program, start of the first period |
| `binary_sensor.fbheiz_heizkreisreg_funktionsstatus_freigabe_pumpe` | Heating circuit pump enabled |
| `sensor.wmz_solar_waermemengenz_waermemenge` | Heat meter, energy (`kWh`) |
| `select.uvr1611_can_1_datum_uhrzeit_stunde` | Controller clock, hour |
| `button.uvr1611_can_1_rescan_controller` | Rescan button |

Your entity ids depend on the names in **your** controller. Find them under
**Settings, Devices & services, Entities**, or open the device page.

### Entity types and categories

| Controller item | HA entity | Category |
|-----------------|-----------|----------|
| Number with unit (`22,3 °C`, `0,0 kW`) | `sensor` with matching device class | none (fast pages) / Diagnostic (slow pages) |
| EIN/AUS, ja/nein, check marks | `binary_sensor` | none (fast pages) / Diagnostic (slow pages) |
| Text (`ZEIT/AUTO`, `UNKALIBRIERT`, version) | `sensor` without unit | Diagnostic |
| Anything with a parameter button `‹›` | `select` | Configuration |
| Output mode | `select` | none |

Units map to device classes: `°C` temperature, `kW` power, `kWh` energy (total increasing), `V` voltage,
`Std`/`Min`/`Sek` duration. `K`, `%` and `l/h` stay plain units. Durations like `20 Std 57 Min` become
hours (20.95 h).

### Enabled by default, and how to enable more

To keep Home Assistant tidy and the BL-NET not overloaded, many entities are **disabled by default**:

| Entity | Enabled by default |
|--------|--------------------|
| Inputs, outputs, output modes | yes |
| Numbers / on-off values on **fast pages** (live function values, function status) | yes |
| Setting `select`s of **functions, time programs, clock** | yes |
| Text sensors of functions, clock, version | yes |
| Numbers / on-off values on **slow pages** (service menu, in/out variables, ...) | no |
| Setting `select`s of input/output parameters, network, messages, data logging, ... | no |

To enable more: **Settings, Devices & services, Entities**, clear the default filter, use the status
filter to show **Disabled** entities, search (e.g. `eingang_1`), open the entity, **Settings**,
**Enable**. The integration reloads and the entity appears after the next parameter refresh
(press [Refresh parameters](#buttons) to speed it up).

For example, the input parameters such as `select.uvr1611_can_1_eingang_1_typ` (sensor type of input 1) are
disabled by default; enable them only if you want to change the controller configuration from Home Assistant.

### Attributes

Every entity created from a controller page has these attributes, handy for debugging and templates:

| Attribute | Example |
|-----------|---------|
| `page` | `580E08` (page id on the controller) |
| `param` | `1D300801` (parameter id, `null` for read-only values) |
| `raw` | `ZEIT/AUTO` or `22,3 °C` (text exactly as the controller shows it) |

## Controller menu to Home Assistant

German menu names as on the BL-NET device:

| Controller menu (German) | In Home Assistant |
|--------------------------|-------------------|
| **Eingaenge** (inputs) | `sensor` `E1`, `E2`, ... on the node device; unused inputs skipped |
| **Ausgaenge** (outputs) | `binary_sensor` / `sensor` `A1`, ... plus mode `select`; unused outputs skipped |
| **Funktionen**: Solarregelung | Function device `Solar W1 (Solarregelung)`: collector temperature, limits, hysteresis, status, in/out variables |
| Funktionen: Waermemengenzaehler | Function device `WMZ SOLAR (Waermemengenz.)`: flow/return temp, power, energy (`kWh`) |
| Funktionen: Zaehler | Function device `BTR.H.SOL (Zaehler)`: operating hours and day counters |
| Funktionen: Ladepumpe | Function device `Boiler SB3 (Ladepumpe)`: pump, feed temperature, status |
| Funktionen: Heizkreisregler | Function device `FBHEIZ. (Heizkreisreg.)`: operating mode, room setpoints, heating curve, shutdown conditions, frost protection |
| Funktionen: Schaltuhr | Function device `Frost SB (Schaltuhr)` |
| **Zeitprogramme** (time programs) | `select` per start/end time, on the function device they belong to (e.g. `Zeitprog. Beginn 1`) |
| **Meldungen** (messages) | Entities on the node device, mostly disabled by default |
| **Netzwerk** (network, data logging) | Entities on the node device, mostly disabled by default (e.g. `Netzwerk Freigabe`) |
| **Datum/Uhrzeit** (clock) | `select` for day, month, year, hour, minute; plus text sensor |
| **Version** | Text sensor `Regelung Winter Betriebssyst` (operating system version) |
| **Ein-/Ausgangsparameter** (input/output parameters) | `select`/`sensor` on the node device, disabled by default (e.g. `select.uvr1611_can_1_eingang_1_typ`) |
| Messwertuebersicht (overview) | Not used, duplicates inputs/outputs |
| CAN monitor node | Sensors on the `CAN_MON (CAN 2)` device |

Pages the controller reports as "Seite nicht verfuegbar" (page not available) are skipped.

## How to control things

All write entities are `select`s. Use the entity card, a dashboard, or the `select.select_option` action.

> **Options are the controller's own choices.** They are loaded lazily from the controller, only for
> **enabled** `select`s, in the background. Until that has happened, a select shows only its current
> value as the single option. Give it a minute after enabling, or after a restart of a fresh install.
> Options are cached, so later restarts are instant.

| What | Entity | Options | Notes |
|------|--------|---------|-------|
| **Digital output mode** | `select.uvr1611_can_1_a1_pumpe_solar1_mode` | `AUTO`, `EIN`, `AUS` | `EIN`/`AUS` = manual (HAND), `AUTO` = controller decides |
| **Mixer / analog output mode** | `select...a10_misch_hzkr_mode` | `AUTO`, `HAND` | The mixer state itself is shown by the sensor `A10 Misch.Hzkr` |
| **Heating circuit operating mode** | `select.fbheiz_heizkreisreg_betrieb` | `STANDBY`, `ZEIT/AUTO`, `NORMAL`, `ABGESENKT`, `PARTY`, `URLAUB`, `FEIERTAG` | `ABGESENKT` = lowered, `ZEIT/AUTO` = follow time program |
| **Room setpoints** | `select.fbheiz_heizkreisreg_raumtemperatur_traum_normal`, `..._traum_absenk` | Whole degrees, e.g. `22 °C` | NORMAL and ABSENK (lowered) setpoints, plus others on the same page |
| **Time programs** | `select.fbheiz_heizkreisreg_zeitprog_beginn_1` and its end time | `00,00`, `00,10`, ... in 10 minute steps | `06,00` means 06:00; days `Mo Di Mi Do Fr Sa So` |
| **Clock** | `select.uvr1611_can_1_datum_uhrzeit_stunde` and day/month/year/minute | Numbers | Year is an offset from 2000 (`026` = 2026) |

Tips:

- The option text is exactly what the controller offers (non-breaking spaces removed), e.g. `22 °C`.
  Open the entity and look at its option list before you write an automation.
- After a write, the integration re-reads the page and shows the new value **immediately**.
- Writes and polls never run at the same time (one global lock), so a write can take a few seconds.

## Examples

### Lower the heating circuit when everybody is away

```yaml
automation:
  - alias: "Heating: lowered mode when away"
    trigger:
      - platform: state
        entity_id: zone.home
        to: "0"
        for: "01:00:00"
    action:
      - action: select.select_option
        target:
          entity_id: select.fbheiz_heizkreisreg_betrieb
        data:
          option: ABGESENKT

  - alias: "Heating: back to time program when someone is home"
    trigger:
      - platform: numeric_state
        entity_id: zone.home
        above: 0
    action:
      - action: select.select_option
        target:
          entity_id: select.fbheiz_heizkreisreg_betrieb
        data:
          option: ZEIT/AUTO
```

### Notify on collector overtemperature

Uses input 1 (collector). Adjust the limit to your system.

```yaml
automation:
  - alias: "Solar: collector too hot"
    trigger:
      - platform: numeric_state
        entity_id: sensor.uvr1611_can_1_e1_tkollektor1
        above: 150
        for: "00:05:00"
    action:
      - action: notify.notify
        data:
          title: "Solar collector overtemperature"
          message: "Collector is at {{ states('sensor.uvr1611_can_1_e1_tkollektor1') }} °C"
```

### Switch a pump to manual and back (script)

```yaml
script:
  solar_pump_manual_on:
    sequence:
      - action: select.select_option
        target:
          entity_id: select.uvr1611_can_1_a1_pumpe_solar1_mode
        data:
          option: "EIN"
      - delay: "00:10:00"
      - action: select.select_option
        target:
          entity_id: select.uvr1611_can_1_a1_pumpe_solar1_mode
        data:
          option: "AUTO"
```

### Energy dashboard (solar heat)

1. Use `sensor.wmz_solar_waermemengenz_waermemenge` (enabled by default, on the `WMZ SOLAR (Waermemengenz.)`
   device). It is a `kWh` sensor with `total_increasing`, so it works directly.
2. **Settings, Dashboards, Energy**, add it as a gas/other energy source or as individual device consumption, or
   create a statistics graph card for it.
3. The heat meter is on the function page, so it updates with the **value interval** (60 s by default).

### Dashboard card

```yaml
type: entities
title: Heating
entities:
  - entity: sensor.uvr1611_can_1_e1_tkollektor1
    name: Collector
  - entity: binary_sensor.uvr1611_can_1_a1_pumpe_solar1
    name: Solar pump
  - entity: select.uvr1611_can_1_a1_pumpe_solar1_mode
    name: Solar pump mode
  - entity: sensor.fbheiz_heizkreisreg_raumtemperatur_traum_ist
    name: Room
  - entity: select.fbheiz_heizkreisreg_raumtemperatur_traum_normal
    name: Room setpoint (normal)
  - entity: select.fbheiz_heizkreisreg_betrieb
    name: Heating mode
```

## Buttons

Both buttons are on the node device (`UVR1611 (CAN 1)`), category *Configuration*.
German names: *Regler neu einlesen* and *Parameter aktualisieren*.

| Button | Entity | What it does | Use it when |
|--------|--------|--------------|-------------|
| **Rescan controller** (*Regler neu einlesen*) | `button.uvr1611_can_1_rescan_controller` | Crawls the whole controller menu again (about 2 minutes), saves the catalog, reloads the integration. Known select options are kept. | You added/removed a function, input or output on the controller, or entities are missing after the first start |
| **Refresh parameters** (*Parameter aktualisieren*) | `button.uvr1611_can_1_refresh_parameters` | Reads the slow pages (settings, time programs, ...) right now instead of waiting for the interval | You changed something on the controller itself, or you just enabled an entity |

## Troubleshooting

| Problem | Cause and fix |
|---------|---------------|
| **"Failed to connect"** during setup | (1) **Single login:** log out of the BL-NET web page in all browsers and try again. (2) A browser tab still open on the BL-NET can keep the session; close it. (3) Wrong IP address or BL-NET not reachable from Home Assistant (try `http://<ip>/` in a browser, then log out again). Details are in the HA log. |
| **"Invalid password"** | Use the password of the **Experte** user (max. 8 characters). Normal user or admin passwords of other systems do not work. |
| A poll fails once while you use the BL-NET in a browser | Expected: only **one login** is possible. A browser session can make one poll fail; the next poll recovers. The reverse is also true: every poll logs you out of the browser. Do not keep the BL-NET page open. |
| Entities show **unavailable** | Controller or BL-NET unreachable, or a poll collided with a browser login. They recover with the next successful poll. Persistent: check the IP, power, network, the HA log. |
| Slow updates / values old | Fast poll is 60 s, parameters 30 min by default (see [Options](#options-polling-intervals)). The BL-NET itself needs about 10 s per full read. |
| Only inputs/outputs, nothing else | First scan not finished (about 2 minutes), or it failed: press **Rescan controller**. |
| A `select` only shows its current value | Options are loaded lazily and only for enabled entities. Wait a minute; if it stays, check the log for `Cannot read select options`. |
| Password rejected after it worked | You changed it on the BL-NET. Use the **Re-authenticate** notification. |
| Entities missing that I expect | Many are disabled by default, see [how to enable](#enabled-by-default-and-how-to-enable-more). |

### Debug logging

```yaml
logger:
  default: warning
  logs:
    custom_components.ta_blnet: debug
```

Restart or reload the logger config, reproduce the problem, then look at **Settings, System, Logs**.

### Diagnostics download

**Settings, Devices & services, Technische Alternative BL-NET**, three dots, **Download diagnostics**.
The file contains the config (password redacted), options, the stored catalog and the latest data. It is useful
for bug reports. Check it before posting it publicly: it contains your controller's names and settings.

## How it works

- **Local polling over HTTP.** Login is a `POST /main.html`, then pages like `can.htm` (CAN nodes),
  `580500.htm` (inputs), `580600.htm` (outputs), `580000.htm` (monitor), function pages `580Exx.htm`, ...
  The cookie is sent manually; logout is `GET /main.html?blL=1`.
- **One login at a time.** The BL-NET has one global session. Every operation (poll, write, scan) is
  `login, work, logout`, serialised by one lock. A browser logged into the BL-NET gets logged out by the next
  poll, and a browser session can make one poll fail.
- **Two polls.** *Fast* (60 s): inputs, outputs, clock, live function values and function status pages.
  *Slow* (30 min): settings, time programs, service menus, network, messages, ...
- **Catalog.** The first scan (breadth-first crawl of the menu, per CAN node) is stored in Home Assistant
  storage (`.storage/ta_blnet.<entry id>`) together with the cached select options.
- **Writes mimic the `‹›` button.** The integration opens the parameter (`par.htm?blp=<id>`) to get the allowed
  options, then submits the same request the web form would (`GET <page>.htm?<field>=<value>`), and re-reads the
  page.
- **Latin-1 pages.** Decimal commas, `&deg;`, thousands separators (`0 939,7 kWh` is 939.7 kWh) are parsed.

### Limitations

- The BL-NET is slow (about 0.6 s per request); a full scan takes about 2 minutes, a fast poll several seconds.
- Values are polled, not pushed. Fast changes (a few seconds) are not visible.
- Only one client can use the BL-NET at a time.
- Tested with UVR1611 and CAN_MON. Other TA controllers behind a BL-NET may work for the common pages but are untested.
- No history from the BL-NET data logger, only the current values.
- Entity names come from the controller (German labels); they are not translated.

### Safety exclusions

The integration **never requests** pages or links that can destroy data or firmware, namely:
factory reset, total reset, controller operating system / firmware, backup load/save, and the
"alle Def. loeschen" action (any `?blx...` link). Pages that time out on the device are skipped as well.
These pages are not exposed as entities and cannot be reached through the integration.

## Development

```bash
pip install -r requirements_test.txt
PYTHONPATH=.:tests pytest
```

Test settings (`pyproject.toml`) already add `--cov=custom_components.ta_blnet` and fail below **100 % line coverage**.
The command above is therefore the complete check; `ruff check custom_components tests` is run in CI as well
(`.github/workflows/tests.yml`).

- `tests/api_fake.py` is a **fake BL-NET server** (aiohttp) serving the saved pages: login, cookie, node
  selection, `par.htm`, writes, access denied and timeout paths. No real device is ever contacted.
- `tests/fixtures/` holds about 130 saved controller pages and the select options of all parameters. The fixtures are
  **redacted** (no real address, names or secrets).
- `tests/test_api.py` / `test_parse.py` cover the client and parser, `test_init.py`, `test_config_flow.py`,
  `test_entities.py` cover the Home Assistant layer with the real parser fed by the fixtures.

## Disclaimer and license

This is an independent community project. It is **not affiliated with, endorsed by or supported by Technische
Alternative RT GmbH**. "UVR1611", "BL-NET" and "CAN" belong to their respective owners. You use it at your own risk;
changing controller settings can affect your heating system.

Licensed under the [MIT License](LICENSE).
