# Session DATA card

- **session_id:**
- **date / location:**
- **photo:** `photos/`
- **nodes:** (zone_id, MAC/board, sensor type, firmware)
- **firmware hash / notes:**
- **sample period:** 5 s
- **decision period:** 60 s
- **network:** phone hotspot / travel router (not campus Wi-Fi)
- **Pi NTP:** enabled; laptop offset ≈
- **reference meter model:**
- **K (inspector busy):** 3
- **shadow mode:** yes
- **Authority:** `rx_log.csv` (+ `rx_raw.jsonl`) is the source of truth for results via **replay**. Live `decisions.csv` is for latency/demo only; after gateway restart with `--resume`, belief state resets and those decision rows are not used for science.
- **Append-only:** never edit/overwrite `rx_log.csv`, `rx_raw.jsonl`, `decisions.csv`, `device_serial.log` after session start; trims only as derived `*_trimmed.*` files.
- **laptop ↔ Pi clock offset (NTP):**
- **device_serial.log copied into this folder:** yes/no

## Event log
| event_id | start_utc | end_utc | type | notes |
|---|---|---|---|---|
| | | | heater / steam / box / power_off | |

## Manual checks
| utc | zone_id | ref_T | ref_RH | node_T | node_RH | checker |
|---|---|---|---|---|---|---|
| | | | | | | |
