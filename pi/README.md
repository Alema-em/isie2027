# Raspberry Pi — shadow gateway

This **is** the algorithm on the gateway:
1. MQTT ingest per zone  
2. Belief update on packet / predict+age on miss (timer)  
3. BAJIS under \(B_t=1\) (optional inspector busy \(K\))  
4. CSV log of decisions + latency (no actuation in shadow mode)

## On a laptop first (no hardware)
```powershell
cd "C:\Users\Alema\OneDrive\Desktop\Design Project\isie2027\pi"
python shadow_gateway.py --dry-run --period 0.2 --steps 20 --K 1
```

## On the Pi (with ESP32 nodes)
```bash
sudo apt install mosquitto mosquitto-clients
pip install paho-mqtt
# flash firmware/esp32_dht11_zone with ZONE_ID=1,2,3 and secrets.h
python3 shadow_gateway.py --mqtt --host 127.0.0.1 --period 60 --K 1 \
  --log ../data/SESSION_S1/shadow_decisions.csv
```

## ESP32
- DHT11 data pin default GPIO4 (change `DHT_PIN` if needed)
- Topic: `zone/{ZONE_ID}/telemetry`
- Copy `secrets.h.example` → `secrets.h`
