# Step 2 — one-node smoke (must pass before overnight S1)

## Important rules
- **`rx_log.csv` is authoritative** for science (replay). `decisions.csv` = latency/demo only.
- **Append-only raw files:** once a session starts, never edit or overwrite `rx_log.csv`, `rx_raw.jsonl`, `decisions.csv`, or `device_serial.log`. Do not SCP a Pi snapshot on top of a live laptop `device_serial.log`. Any trim → a **derived** file (e.g. `device_serial_trimmed.log`) produced by a script; note that in `DATA.md`.
- **One logger per session folder:** stop the previous `serial_log.py` before starting a new `--session`. Point serial at `data/<session>/device_serial.log` only.
- **Smoke unplug:** power the node from the **laptop USB** and pull the cable for 5 minutes (tests reboot + serial reconnect together). Power-bank + separate serial is for later if you have two cables.
- After session: stop serial logger first; then copy `device_serial.log` into Pi `data/<session>/` (or merge carefully without clobbering); record laptop↔Pi clock offset in `DATA.md`.
- Prefer `raspberrypi.local` if mDNS works; else check Pi IP each session for `secrets.h`.

## Pi broker + Python
```bash
sudo apt update
sudo apt install -y mosquitto mosquitto-clients python3-paho-mqtt
# Mosquitto 2.x: allow ESP32 on the hotspot LAN (testbed only)
echo -e "listener 1883 0.0.0.0\nallow_anonymous true" | sudo tee /etc/mosquitto/conf.d/isie.conf
sudo systemctl enable --now mosquitto
sudo systemctl restart mosquitto
timedatectl status
# From laptop: mosquitto_sub -h <pi-ip> -t 'zone/#' -v
```
Do **not** use `pip3 install paho-mqtt` on Bookworm (externally-managed). Apt package is fine; gateway falls back if `CallbackAPIVersion` is missing.

Use **phone hotspot / travel router**.

## Flash (BME280)
- `firmware/esp32_bme280_zone/` + `secrets.h` (`ZONE_ID=1`, `MQTT_HOST=<pi-ip>`)
- Serial: `BME280 OK`, `boot_id`, `TX` / `TX_SKIP`

## Smoke run (tmux)
```bash
tmux new -s gw
cd ~/isie2027/pi   # or your path
python3 shadow_gateway.py --mqtt --host 127.0.0.1 --period 60 --session S0_smoke --K 3 --zones 1
# Ctrl-b d
```
Laptop:
```bash
python tools/serial_log.py COM5 data/S0_smoke/device_serial.log
```
Same `--session` without `--resume` must be **refused**.

## Protocol
1. 30 min connected  
2. Unplug USB 5 min  
3. Replug  
4. Photo → `data/S0_smoke/photos/`  
5. Fill `DATA.md`; copy serial log onto Pi  

## Pass checks
- Contiguous `seq` before unplug  
- After replug, `boot_id` **increases**; if serial open also resets the board, every increase must line up with unplug and/or `# PORT_OPEN` (not a hard “exactly +1” only)  
- `delta` climbs during gap; `latency_us` present  
- `errors.log` empty (or explained)  
- Session reuse without `--resume` refused  
- `device_serial.log` has TX lines and `# PORT_LOST` / `# PORT_OPEN`  
