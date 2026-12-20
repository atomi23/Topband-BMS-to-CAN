# Web interface and settings

[Deutsch](webinterface.md) · **English**

[← Documentation overview](../README.en.md)

On this page: [Dashboard](#dashboard) · [Web UI login (optional)](#web-ui-login-optional) · [Thermostat](#thermostat) · [Status LED](#status-led) · [Sherlock and file manager](#sherlock-and-file-manager)

## Dashboard

Select **DE** or **EN** to switch between German and English. The dashboard tells the browser which language the page uses and also translates the active limit labels (**Charge** and **Discharge**). Switching languages does not change any readings. Reloading the page restores German.

These screenshots are from an earlier V2.03 build. On current `main`, the percentage tile is labeled **STATE OF CHARGE** in English; **CAPACITY** still shows capacity in Ah. The browser tab (`Topband V2.09`) and dashboard heading (`Topband V2.09 Master`) are generated from `FW_VERSION`.

The dashboard attempts to fetch fresh data from `/data` every two seconds. It skips further polls while a request is in progress. If the full response has not arrived after five seconds, the browser aborts the request.

On a timeout or any other error, a **No live data** banner with an orange border appears at the top. The last displayed readings and status indicators stay visible but are dimmed. **Stale values · Last updated: HH:MM:SS** shows the time of the last successful update. If no data has arrived yet, the banner says **No readings received yet.** When a request succeeds again, the warning disappears and the dashboard updates.

| Dashboard | BMS Detail |
|---|---|
| ![Dashboard](screenshots/v203_dashboard.png) | ![BMS Cells](screenshots/v203_bms_detail.png) |

| Settings | Mobile |
|---|---|
| ![Settings (MQTT details hidden)](screenshots/v203_settings.png) | ![Mobile](screenshots/v203_mobile.png) |

[Wi-Fi, BMS count and cell count on first start](installation.en.md#first-start) · [MQTT and Home Assistant](mqtt.en.md)

## Web UI login (optional)

On current `main`, the web interface (`MODE_SMART_WIFI`, across all four `.ino` sketches) supports an optional HTTP Basic login. Login is **off by default** — without a stored password, access remains open as before.

- **Setup:** Under **Settings & Tools → WEB UI LOGIN (OPTIONAL)**, enter a password in **New Web UI password** (at most 180 bytes) and apply it with **SAVE & REBOOT**. The username is fixed to `admin`.
- **Keep or disable:** Leaving the password field blank when saving keeps the current password. Checking **Clear password and disable login** and saving removes the stored password and turns login off again. `/data` never returns the password; changes are accepted only via `POST` from the gateway's own Web UI.
- **Protected endpoints:** When login is enabled, all 14 dashboard and management routes require authentication (`/`, `/data`, `/save`, `/sim`, BMS service and AutoConfig under `/svc/...`, Home Assistant discovery under `/ha/discovery/...`, and SD file manager and Raw Spy under `/sd/...`). Requests to the WiFiManager portal over the **home Wi-Fi (station network)** — including Wi-Fi setup, restart, erase, and OTA upload (`/u`, rejected before any flash write) — are also protected.
- **Open setup hotspot:** Requests arriving over the open setup hotspot (`Victron-Gateway-Setup`) are intentionally **not** challenged, so the password is never sent over the open access point and captive-portal redirects continue to work.
- **Security note:** HTTP Basic Auth sends credentials unencrypted over HTTP. Use Web UI login only on a trusted local network.

## Thermostat

Protects LiFePO4 cells from frozen charging and overheating.
- Split limits: Separate temperature ranges for Charging (e.g., > 5°C) and Discharging (e.g., > -10°C).
- Selectable logic: Choose in "Expert Mode" between "Max Safety" (Worst sensor rules) or "Average" (Average of all sensors).

## Status LED

- 🟣 Purple: Connecting to WiFi...
- 🔵 Blue (Pulsing): Searching BMS / Scanner Mode.
- 🟢 Green (Breathing): System Healthy / Running.
- 🟡 Yellow: Warning (Cell Drift or Limits reached).
- 🔴 Red (Strobe): CRITICAL ALARM (Cutoff / Overheat).

## Sherlock and file manager

- **Spy mode:** Captures unknown raw data to the SD card.
- **Web file manager:** Download or delete logs and files directly in the browser.
