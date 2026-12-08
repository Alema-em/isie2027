# S1_baseline — undisturbed overnight single-node baseline

- **session_id:** S1_baseline
- **date / location:** 2026-12-04 Dubai (home lab); leave node + room undisturbed ≥8 h
- **photo:** (optional during baseline; use S0 breadboard photo as wiring reference)
- **nodes:** zone_id=1, ESP32 COM6, BME280, firmware `esp32_bme280_zone`
- **sample period:** 5 s
- **decision period:** 60 s
- **network:** Alema's S23 FE phone hotspot (2.4 GHz); Pi `192.168.18.245`
- **Pi NTP:** synchronized, NTP active (`timedatectl`)
- **K (inspector busy):** 3
- **shadow mode:** yes
- **Authority:** `rx_log.csv` (+ `rx_raw.jsonl`) for science via replay; `decisions.csv` latency/demo only
- **Append-only:** never edit/overwrite `rx_log.csv`, `rx_raw.jsonl`, `decisions.csv`, `device_serial.log` after start
- **laptop ↔ Pi clock offset (NTP):**
  - Laptop `w32tm /stripchart /computer:time.windows.com /samples:3` at start: ~**+0.75 to +0.80 s** vs time.windows.com (samples +0.764, +0.802, +0.752 s)
  - Pi: NTP active / clock synchronized (Asia/Dubai). Record simultaneous Pi UTC at gateway start in run_meta.
- **device_serial.log:** laptop path `data/S1_baseline/device_serial.log` — do not overwrite from Pi until logger stopped
- **Excursions:** none planned during baseline (undisturbed). Use this run to set excursion limits later; BME280 may drift ~1–2 °C over hours.

## Run closed
- **gateway start:** 2026-12-04T00:05:08Z (`run_meta_20261204T000508Z.json`)
- **stopped:** 2026-12-04T10:33:39Z (~**10.5 h**)
- **counts:** ~7543 `rx_log` rows, ~629 decision steps, serial seq ~7781 boot_id=2
- Serial logger stopped first; Pi gateway files pulled to laptop **without** overwriting serial; then serial copied to Pi.

## Event log
| event_id | start_utc | end_utc | type | notes |
|---|---|---|---|---|
| S1 | 00:05:08Z | 10:33:39Z | baseline | no intentional disturbance |

## Manual checks
| utc | zone_id | ref_T | ref_RH | node_T | node_RH | checker |
|---|---|---|---|---|---|---|
| | | | | | | |
