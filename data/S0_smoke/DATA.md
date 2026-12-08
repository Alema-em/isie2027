# S0_smoke — one-node MQTT smoke (ESP32 + BME280)

## Network / clocks
- Hotspot: **Alema's S23 FE** (phone personal hotspot, 2.4 GHz; laptop + Pi + ESP32 on same LAN)
- Pi IP: `192.168.18.245` (`raspberrypi.local`)
- MQTT: Mosquitto on Pi `0.0.0.0:1883`, anonymous (testbed only)
- Pi `timedatectl` (during pull ~23:57Z): timezone Asia/Dubai; **System clock synchronized: yes**; **NTP service: active**
- Laptop clock: Windows; session times below are from device serial (UTC) and Pi gateway (UTC). Expected laptop↔Pi offset ~0–1 s on same hotspot with NTP; not measured with a simultaneous NTP query during the run — note for S1 to log `w32tm` / compare once at start.

## Node / firmware
- ESP32 DevKit, COM6 (CP210x), sketch `firmware/esp32_bme280_zone/`
- BME280 on I²C GPIO21=SDA, GPIO22=SCL (photo: `photos/breadboard_esp32_bme280.jpg`)
- `ZONE_ID=1`, `MQTT_HOST=192.168.18.245`, sample ~5 s

## Timeline (UTC)
| Event | Time (UTC) | Notes |
|---|---|---|
| Gateway start | 2026-12-03T23:09:23Z | tmux `gw`, session `S0_smoke`, period 60 s, K=3 |
| First useful TX in serial window | ~23:09:21Z | boot_id=1 |
| Last TX before unplug | 23:39:01Z | seq=368, boot_id=1 |
| PORT_LOST (USB unplug) | 23:39:02Z | ~5 min intentional outage |
| PORT_OPEN (replug) | 23:44:56Z | |
| First TX after replug | 23:45:00Z | boot_id=2, seq=0 |
| Gateway stop | ~23:46–23:47Z | after recovery decisions |

## Event log
- ~30 min connected then ~6 min USB unplug (laptop USB power+serial).
- Belief aging visible in `decisions.csv` steps 31–35 (`miss_`, delta 1…5), then delta 0 after replug (step 36+).

## Manual checks
- Serial: contiguous seq boot1 12→368 then boot2 from 0; 0 TX_SKIP during connected window checked earlier.
- Gateway: `rx_log.csv` + `decisions.csv` + `rx_raw.jsonl` + `run_meta_*.json` present (copied from Pi).
- No `errors.log` created (gateway did not write errors for this run).

## Integrity note (process failure, not pipeline)
- **`device_serial.log` was altered after capture:** after the gateway stop, an SCP of the Pi snapshot back onto the laptop overwrote a longer local serial capture. Boot 2 then appears to jump from seq **23 → 148** (seq 24–147 missing in the laptop file). Original longer laptop stream is **not recoverable**.
- Smoke **PASS** is based on **`rx_log.csv` / `decisions.csv` / `rx_raw.jsonl`** (and the pre-overwrite serial content that still matches those packets). Do not treat the current `device_serial.log` as a complete raw record for boot 2 after seq 23.
- **Append-only rule (going forward):** never edit or overwrite `rx_log.csv`, `rx_raw.jsonl`, `decisions.csv`, or `device_serial.log` after a session starts. Trimming → derived file only (e.g. `device_serial_trimmed.log` via a script). Pulls from Pi must land beside the laptop serial log, not replace it, until the logger is stopped and the session is closed.
