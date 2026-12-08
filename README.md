# Zone gateway

ESP32 nodes sample temperature and humidity and POST each reading to a Raspberry Pi. The Pi keeps a belief and a belief age for each zone. Once a minute it logs Wait, Query or Act. Act is written to the log. Nothing is sent to an actuator.

Live choices are what the gateway logged. A comparison is computed later by replaying those logs.

## Layout

- `algorithm/` chooses the action and replays a stored log
- `dashboard/server.py` is the HTTP receiver on port 8080
- `firmware/esp32_dht11_zone` is the node sketch
- `pi/shadow_gateway.py` is an older MQTT receiver

## Run the receiver

Debian will not take a normal `pip install` into the system Python. Use apt.

```
sudo apt-get update && sudo apt-get install -y python3-flask
python3 dashboard/server.py --session SESSION_NAME
```

Open `http://<pi>:8080`. A new session name writes `rx_log.csv`, `decisions.csv` and `queries.csv` under `data/<session>/`.

```
python dashboard/selftest_gateway.py
```

## Flash a node

Copy `firmware/esp32_dht11_zone/secrets.h.example` to `secrets.h` and set the network name, the password and the gateway address. `secrets.h` is not in this repository.

Wire the DHT11 to 3.3 V, GPIO 4 and GND. Pass the zone as a build flag.

```
arduino-cli compile --fqbn esp32:esp32:esp32 --build-property "compiler.cpp.extra_flags=-DZONE_ID=1" firmware/esp32_dht11_zone
arduino-cli upload -p COM6 --fqbn esp32:esp32:esp32 firmware/esp32_dht11_zone
```

Use `-DZONE_ID=2` or `-DZONE_ID=3` for the other boards. The node POSTs to `/api/telemetry` and polls `/api/cmd?zone=N`.
