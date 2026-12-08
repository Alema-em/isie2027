# Hardware reconnect + smoke test (very detailed)

Goal: **one ESP32 + one BME280** talking to the **Raspberry Pi** over a phone hotspot for 30 minutes, then unplug 5 minutes.

Use only BME280 for this smoke test (leave MPU / BH1750 / MAX30102 off the board to reduce wiring mistakes).

---

## A. What you need on the table

| Item | Notes |
|---|---|
| ESP32 DevKit | USB cable that carries data (not charge-only) |
| BME280 breakout | 3.3 V module (not 5 V-only) |
| Breadboard + jumper wires | 4 wires minimum: 3V3, GND, SDA, SCL |
| Laptop | Arduino IDE or PlatformIO; Serial Monitor / `serial_log.py` |
| Raspberry Pi | Same LAN as phone hotspot; Mosquitto |
| Phone | Hotspot on (2.4 GHz preferred for ESP32) |

Optional tonight: power bank (not required for smoke — laptop USB is fine).

---

## B. Wire ESP32 ↔ BME280 only

Match your old project pins (**GPIO21 = SDA, GPIO22 = SCL**).

### Power rails (same as your old diagram)
1. Put the ESP32 on the left of the breadboard (or beside it with Dupont wires).
2. **Red:** ESP32 **3V3** → breadboard **+** rail.  
3. **Black:** ESP32 **GND** → breadboard **−** rail.  
   (If you use both rails, jumper top+ to bottom+ and top− to bottom−.)

### BME280 (4 pins only)
| BME280 pin | Goes to |
|---|---|
| **VCC** (or VIN / 3V3) | Breadboard **+** (3.3 V) — **not 5 V** |
| **GND** | Breadboard **−** |
| **SDA** | ESP32 **GPIO21** (often labelled 21) |
| **SCL** | ESP32 **GPIO22** (often labelled 22) |

Leave **SDO / CS / ADDR** alone unless your module docs say otherwise (many boards already set address 0x76 or 0x77).

### Do / don’t
- **Do** use **3V3**, not VIN/5V, for the BME280.  
- **Don’t** connect the other three sensors for this smoke test.  
- **Don’t** share 5 V into a 3.3 V-only BME280.  
- Double-check you didn’t swap SDA/SCL.

### Quick continuity check before power
- 3V3 rail not shorted to GND (multimeter continuity should **not** beep between + and −).

---

## C. Phone hotspot + who joins what

1. On the phone: turn on **Personal Hotspot**.  
2. Note hotspot name + password.  
3. Connect **Pi** to that hotspot (Wi‑Fi).  
4. Connect **laptop** to the **same** hotspot (so you can SSH / `mosquitto_sub`).  
5. ESP32 will join via `secrets.h` (same SSID/password).

Campus Wi‑Fi often blocks device-to-device MQTT — **don’t use it** for this test.

### Find the Pi’s IP
On the Pi (monitor or SSH):
```bash
hostname -I
```
Example: `192.168.43.57` — you need this for `MQTT_HOST` and for laptop `mosquitto_sub`.

Also try:
```bash
ping raspberrypi.local
```
If that works, you can use `raspberrypi.local` as `MQTT_HOST`.

---

## D. Raspberry Pi software (once)

SSH into the Pi (or use keyboard):

```bash
sudo apt update
sudo apt install -y mosquitto mosquitto-clients python3-paho-mqtt
```

Allow the ESP32 to reach the broker (Mosquitto 2.x defaults to localhost-only):

```bash
echo -e "listener 1883 0.0.0.0\nallow_anonymous true" | sudo tee /etc/mosquitto/conf.d/isie.conf
sudo systemctl enable --now mosquitto
sudo systemctl restart mosquitto
timedatectl status
```

Copy the project onto the Pi if it isn’t there yet (USB stick, `scp`, or git). You need at least:

`isie2027/pi/shadow_gateway.py`  
`isie2027/algorithm/` (bajis.py, belief.py)

Example path used below: `~/isie2027/`

---

## E. Laptop: prepare firmware

1. Install libraries in Arduino IDE (or PlatformIO):  
   - **Adafruit BME280**  
   - **Adafruit Unified Sensor**  
   - **PubSubClient**  
   - **ArduinoJson** (v6)
2. Board: **ESP32 Dev Module**, correct COM port, upload speed 115200.
3. Open folder:  
   `Design Project/isie2027/firmware/esp32_bme280_zone/`
4. Copy `secrets.h.example` → `secrets.h` and edit:

```cpp
#pragma once
#define WIFI_SSID "YourPhoneHotspotName"
#define WIFI_PASSWORD "YourHotspotPassword"
#define MQTT_HOST "192.168.x.x"   // Pi IP from hostname -I
#define ZONE_ID 1
```

5. Upload the sketch.

---

## F. First power-up checks (before 30‑minute run)

### 1) Serial on laptop
Arduino Serial Monitor **115200**, or:

```powershell
cd "C:\Users\Alema\OneDrive\Desktop\Design Project\isie2027"
python tools\serial_log.py COM5 data\S0_smoke\device_serial.log
```

(Use your real COM port from Device Manager.)

You should see something like:
```text
ZONE_ID=1 boot_id=... BME280=OK
TX {"zone_id":1,"seq":0,"boot_id":...,"T":26.3,"RH":48.1,...}
```

| If you see | Meaning / fix |
|---|---|
| `BME280=FAIL` | Wiring / 3V3 / SDA↔SCL swap / bad module |
| `TX_SKIP` only, forever | Wi‑Fi OK maybe but MQTT not reachable — wrong `MQTT_HOST`, Mosquitto not listening on `0.0.0.0`, or ESP not on hotspot |
| No Serial | Wrong COM / bad cable |

### 2) Packets on the Pi / laptop
From laptop (same hotspot):

```bash
mosquitto_sub -h <pi-ip> -t "zone/#" -v
```

You should see JSON every ~5 s. **If this is empty, do not start the gateway yet.**

---

## G. Start the gateway (Pi, in tmux)

```bash
tmux new -s gw
cd ~/isie2027/pi
python3 shadow_gateway.py --mqtt --host 127.0.0.1 --period 60 --session S0_smoke --K 3 --zones 1
```

Detach: `Ctrl-b` then `d`.

Copy session template:

```bash
mkdir -p ~/isie2027/data/S0_smoke/photos
cp ~/isie2027/data/_templates/DATA.md ~/isie2027/data/S0_smoke/DATA.md
```

Fill `DATA.md` as you go (time, hotspot name, Pi IP, boot_id you saw).

---

## H. Smoke protocol (exactly)

1. Confirm `mosquitto_sub` shows packets **and** gateway prints decision rows every 60 s.  
2. Leave running **30 minutes**.  
3. **Unplug the ESP32 USB from the laptop for 5 minutes** (node dies; serial shows `# PORT_LOST`).  
4. Plug USB back in; wait for Wi‑Fi + MQTT; you should see new `boot_id` and `TX` again; serial `# PORT_OPEN`.  
5. Take a **photo** of the breadboard → save into `data/S0_smoke/photos/`.  
6. Stop gateway (`tmux attach -t gw` → Ctrl-C) after a few minutes of recovery.  
7. Copy `device_serial.log` from the laptop into the Pi’s `data/S0_smoke/` folder.  
8. On laptop, confirm this fails (session protect):

```bash
python3 shadow_gateway.py --mqtt --session S0_smoke --zones 1
# must refuse unless --resume
```

---

## I. Pass / fail (what to look at)

On Pi, open:

`~/isie2027/data/S0_smoke/rx_log.csv`  
`~/isie2027/data/S0_smoke/decisions.csv`

| Check | Pass if |
|---|---|
| Seq before unplug | Increases 0,1,2,… with few gaps |
| After replug | `boot_id` higher than before; seq may restart at 0 |
| During unplug | `decisions.csv` `delta` for zone 1 climbs |
| Latency | `latency_us` column filled |
| Serial log | Has `TX` lines and `# PORT_LOST` / `# PORT_OPEN` |
| Reuse session | Second start without `--resume` refused |

---

## J. If something fails — quick triage

1. **No Serial** → cable/COM.  
2. **BME280=FAIL** → rewire 3V3/GND/21/22.  
3. **TX_SKIP only** → Pi IP wrong; Mosquitto listener; ESP not on hotspot (`WiFi.status`).  
4. **mosquitto_sub empty** → same as 3; also `sudo systemctl status mosquitto`.  
5. **Gateway no rows** → MQTT topic must be `zone/1/telemetry`; gateway uses `127.0.0.1` on Pi.  
6. **Board resets when serial_log opens** → expected sometimes; check `boot_id` against unplug + `# PORT_OPEN`, not “exactly +1 only”.

---

## K. Physical layout reminder (minimal)

```
ESP32 3V3  ----red----+---- BME280 VCC
ESP32 GND  ---black----+---- BME280 GND
ESP32 21   ---yellow---+---- BME280 SDA
ESP32 22   ---green----+---- BME280 SCL
USB -------- laptop (power + serial for smoke)
```
