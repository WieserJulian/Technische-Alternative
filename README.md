# Technische Alternative BL-NET for Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/)
[![Validate](https://github.com/WieserJulian/-HA-Technische-Alternative/actions/workflows/validate.yml/badge.svg)](https://github.com/WieserJulian/-HA-Technische-Alternative/actions/workflows/validate.yml)

Custom integration for the **Technische Alternative BL-NET** (Bootloader-NET) web interface.
It reads the CAN bus controllers behind the BL-NET (for example a **UVR1611**) and lets you
switch the output modes, all locally over HTTP.

> Not affiliated with Technische Alternative RT GmbH. Use at your own risk: switching outputs
> changes how your heating system works.

## What you get

One device per CAN node the BL-NET sees:

| Node type | Entities |
|-----------|----------|
| UVR1611 (and similar) | `sensor` per input (temperatures, flow l/h, ...) |
| | `binary_sensor` per digital output (on/off) |
| | `sensor` for analog outputs (V) and the mixer state (AUF / ZU / AUS) |
| | `select` per output for the mode: `AUTO` / `EIN` / `AUS` (digital), `AUTO` / `HAND` (mixer, analog) |
| CAN monitor (CAN_MON) | `sensor` for the values on its page (room temperature) |

Unused inputs and outputs (`----- unbenutzt`) are skipped. Entity names use the TA numbering:
`E1 TKollektor1`, `A1 Pumpe-Solar1`, ...

## Installation

### HACS (custom repository)
1. HACS → ⋮ → **Custom repositories** → add `https://github.com/WieserJulian/-HA-Technische-Alternative`, category **Integration**.
2. Install **Technische Alternative BL-NET** and restart Home Assistant.

### Manual
Copy `custom_components/ta_blnet` into your Home Assistant `config/custom_components/` folder and restart.

## Configuration
**Settings → Devices & services → Add integration → Technische Alternative BL-NET**

| Field | Value |
|-------|-------|
| Host | IP address of the BL-NET, e.g. `192.168.1.151` |
| Expert password | Password of the **Experte** user (max. 8 characters) |

## How it works
- The BL-NET has no API, so the integration reads its web pages (`can.htm`, `580500.htm` inputs,
  `580600.htm` outputs, `580000.htm` CAN monitor).
- The BL-NET allows **one login at a time**. Every poll (60 s) logs in, reads all nodes and logs out
  again. If you are logged in to the BL-NET web page in a browser at the same time, you will be
  logged out by the next poll.
- A full read of a UVR1611 plus a CAN monitor takes about 10 seconds; the BL-NET is slow.
- Setting an output mode does the same thing as the `‹›` button on the BL-NET output page.

## Development
```bash
python3 tests/test_parse.py   # parser check against saved BL-NET pages (needs aiohttp)
```

## License
MIT
