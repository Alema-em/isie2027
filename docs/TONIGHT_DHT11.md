# Tonight with the three DHT11 modules

BME280 S1 stays as plumbing. Do not overwrite `data/S1_baseline`. New logs go to `data/DHT_tonight/`.

The blue module is a DHT11. Wire each board: **+ → 3V3**, **out → GPIO 4**, **− → GND**. Flash `ZONE_ID` 1, 2, and 3.

## What actually has to be redone

| Keep | Redo on DHT11 |
|---|---|
| Algorithm, figure, draft prose | Quiet baseline (even 60–90 min is usable if you write the real duration) |
| BME numbers only as “pipeline bring-up” | Labelled heat/humidity on at least two zones |
| | Three power-offs during an excursion |
| | A few minutes with two zones disturbed at once |
| | Reference meter at the start and at each peak |

A fresh 10.5 h quiet run will not finish tonight. Start logging as soon as the nodes associate, do the disturbances in one block, then leave the nodes on for a quiet tail until you sleep. The paper states the hours you actually recorded.

## Order

1. `python dashboard/server.py` and open `http://<this-pc>:8080` on the phone hotspot (same Wi-Fi as the nodes).
2. In `secrets.h`, set Wi-Fi and `GATEWAY_HOST` to this PC. MQTT is off in the DHT sketch (`USE_HTTP 1`).
3. Flash three boards. Confirm three cards on Live.
4. 20 min hands-off (quiet).
5. Disturb zone 1, note start/stop and the reference reading. Repeat zone 2. Overlap both for a few minutes. Power-off a node twice during a disturbance and once more after.
6. Hands-off quiet tail.
7. Write times in `data/DHT_tonight/DATA.md` before you close anything.

Sir asked not to depend on the MQTT broker. The dashboard is the receiver: nodes POST `/api/telemetry` and poll `/api/cmd`. The lossy hop is still Wi-Fi. Replay CSVs are written beside the dashboard.
