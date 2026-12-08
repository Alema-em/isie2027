# Raspberry Pi — HTTP gateway

This is the program the nodes talk to. Do not start `shadow_gateway.py` or Mosquitto for the DHT11 sessions.

The ESP32 boards POST `http://<pi-ip>:8080/api/telemetry` and poll `http://<pi-ip>:8080/api/cmd?zone=N`. `GATEWAY_HOST` in the node firmware must be the Pi address on the phone hotspot. Reflash each board after that address changes. The DHT11 boards used for `DHT_quiet` were flashed for `192.168.22.245`.

## Copy onto the Pi

From the laptop, with the Pi on the same network:

```bash
scp -r algorithm dashboard pi pi@<pi-ip>:~/isie2027/
```

On the Pi, `pip install` into the system Python fails with PEP 668. Use apt:

```bash
sudo apt-get update && sudo apt-get install -y python3-flask
cd ~/isie2027
python3 dashboard/server.py --session SESSION_NAME
```

Health check is on unless you pass `--no-health`. A new session writes `run_meta.json` (code hash, `health=on`, `n_f=2`, `C_q=0.05`) plus `rx_log.csv`, `decisions.csv`, and `queries.csv`. Do not reuse `data/DHT_disturb`.

Open `http://<pi-ip>:8080` and confirm the three zone ids in `rx_log.csv` are arriving at the Pi, not at the laptop.

## SD card

If the Pi is off and the card is in the laptop, copy the same `algorithm/`, `dashboard/`, and `pi/` folders onto the card's home directory at `/home/pi/isie2027/`. The card was not mounted on this laptop when this note was written.
