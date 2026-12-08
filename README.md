# Belief-age inspection scheduling

Three ESP32 boards, each with a DHT11, sample a storage zone and post the reading to a Raspberry Pi. The Pi is the gateway. It keeps a belief `q` that the zone is outside its limit and a belief age `Δ` counted in minutes since the last reading. Once a minute it chooses Wait, Query or Act. The nodes only sample, report and answer a query.

The conference draft is in `overleaf/`. The authors on that draft are Alema Emran, Mithun Mukherjee, Hena Mukkath, Mian Guo, Pranav M. Pawar and Qi Zhang.

## What the gateway decides

Wait leaves the zone alone. Query asks that node for one fresh reading. Act sends a person to look at the zone. Query only buys a reading. The room changes when someone acts on it.

The inspection loss is a pair `(normal, excursion)`.

| Action | Normal | Excursion |
| --- | ---: | ---: |
| Act | 1.0 | 0.2 |
| Wait | 0.0 | 2.5 |

Query is not in that table. One query protocol costs `C_q = 0.05`. That cost is not multiplied by the zone weight.

The gateway queries when four things are true at once. The zone is at least one minute stale. No query for that zone is already in flight. The expected value of the reading is above 0.05. The zone has not already failed `n_f = 2` query protocols. On a normal zone, after one missed report, that value is about `2.3 · a_i · w_i · (1 − p^(r+1))`. The closed form and the crossover near `q ≈ 0.30` are in `docs/QUERY_BEFORE_DISPATCH.md` and `overleaf/draft_system.tex`.

A query waits 10 seconds and is sent up to 3 times (`r = 2`) under the same query id. The outcomes in `queries.csv` are `sent`, `retry`, `reply`, `timeout_fail` and `stale_ignored`. A command older than 35 seconds cannot be answered. Two failed protocols in a row produce an Act with reason `failed_query`. A later report from that zone clears the fail count. `algorithm/replay_compare.py` clears the count on a report as well.

If relative humidity stays at or above 99.5% for two decision steps, humidity is dropped from the likelihood and the step uses temperature. The reason string then ends in `rh_saturated`. `--no-health` keeps the saturated humidity in the likelihood.

Zone weights are 1.5, 1.0 and 0.7 for electronics, paper and supplies. The limits used in this lab are 30 °C and 70% RH. The belief transition placeholders are `a, b = 0.03, 0.12` for zone 1, `0.06, 0.25` for zone 2 and `0.08, 0.30` for zone 3. After an Act the inspector is busy for `K = 3` decision steps. The horizon is 5, `eta` is 0.15 and `d_max` is 5.

Each node samples every 5 seconds and posts every sample. The gateway decides every 60 seconds. A sample that lands on that minute is tagged `cause=periodic`.

## Nodes

Wire the DHT11 to 3.3 V, GPIO 4 and GND. Do not use the 5 V pin. The zone id is a compile flag.

```
arduino-cli compile --fqbn esp32:esp32:esp32 --build-property "compiler.cpp.extra_flags=-DZONE_ID=1" firmware/esp32_dht11_zone
arduino-cli upload -p COM6 --fqbn esp32:esp32:esp32 firmware/esp32_dht11_zone
```

Repeat with `-DZONE_ID=2` and `-DZONE_ID=3`. Opening the serial port resets the ESP32, so do not hold the port open during upload.

Copy `firmware/esp32_dht11_zone/secrets.h.example` to `secrets.h` on the machine that flashes the boards. Set the hotspot name, the password and `GATEWAY_HOST` to the Pi address. `secrets.h` is gitignored.

| Zone | MAC |
| --- | --- |
| 1 | `d8:bf:c0:98:87:b4` |
| 2 | `8c:94:df:6c:28:8c` |
| 3 | `8c:94:df:6c:04:64` |

USB is for flashing. After that, power the board from a charger or a laptop USB port that keeps the ESP32 running. On 8 Dec 2026 one charger reset zone 2 over and over. The boot id climbed past 1200 and the board posted nothing until it was moved to a laptop USB port.

`firmware/esp32_bme280_zone` is the earlier one-node sketch used for `S1_baseline`.

## Run the gateway on the Pi

Debian refuses a normal `pip install` into the system Python. Install Flask with apt, then start a new session name.

```
sudo apt-get update && sudo apt-get install -y python3-flask
cd ~/isie2027
python3 dashboard/server.py --session SESSION_NAME
```

The process listens on `0.0.0.0:8080`. Leave it in the foreground. Stopping it ends the session. A new name creates `data/<session>/` with `rx_log.csv`, `decisions.csv`, `queries.csv` and `run_meta.json`. The meta file stores a hash of `bajis.py`, `belief.py` and `server.py`, together with health, `n_f`, `C_q`, `K` and the 60 second decision period.

Do not start `pi/shadow_gateway.py` or Mosquitto for the DHT11 sessions. That program is the older MQTT path. `pi/README_HTTP.md` has the copy steps.

The page at `http://<pi>:8080` plots temperature, humidity, belief and belief age. It also lists each Wait, Query or Act. The Save button on the settings tab writes into the session that is open.

Without the boards:

```
python dashboard/selftest_gateway.py
```

The test uses a temporary directory. It checks a silent zone, a reply on the second attempt, a late reply, a saturated humidity step and a fresh report that clears a fail streak. The last line is `SELFTEST OK`.

## How the data were collected

Raw logs are append-only. Do not edit `rx_log.csv`, `rx_raw.jsonl`, `decisions.csv` or `device_serial.log` after a session has started. A shorter copy belongs in a new file, with a note in that session's `DATA.md`.

Times below are UTC. Local time in the lab is UTC+4.

### S1_baseline

One BME280 on zone 1, posted to a Pi at `192.168.18.245` over a phone hotspot. The gateway started at 2026-12-04T00:05:08Z and stopped at 2026-12-04T10:33:39Z, about 10.5 hours, with 7542 received rows and no planned disturbance. Details are in `data/S1_baseline/DATA.md`. This file is bring-up. It is the calm trace used to check the scheduler. It is not the DHT11 deployment.

Replay of the second half (about 315 steps, limits fit on the first half, three seeds) is in `docs/S1_QUIET_BASELINE_TABLE.md`. With `n_f = 2`, injected loss `p = 0.3` gives a query rate of 0.21 to 0.24, 1 to 4 failed protocols and 0 false dispatches. At `p = 0.5` the query rate is 0.34 to 0.35, failed protocols are 9 to 19 and false dispatches stay 0.

### DHT_disturb

Three DHT11 boards posted to a laptop receiver on the evening of 7 Dec 2026. The event list is `data/DHT_disturb/DATA.md`. From 22:30 to 22:52 the nodes sat untouched. Zone 1 then had a hot mug, zone 2 had a hot mug, both were heated together and zone 1 was unplugged three times for 116 s, 117 s and 115 s. Two unplugs were during heat. The third was after the mug was removed, while humidity was still stuck at 100%. There was no reference thermometer.

For a later replay, an excursion is a logged heat window whose mean temperature is at least 30 °C. Humidity still at or above 99% after the temperature has fallen below 30 °C is a wet sensor, not an excursion. Blowing on zone 3 was a wiring check, not an excursion. This session is the fitting set for the hot-temperature model. The fit uses temperature only because humidity saturated. The laptop receiver did not retry queries and did not keep a fail streak, so its `decisions.csv` is not a result.

The laptop receiver was stopped at 2026-12-08T01:08:08Z. The last packet in the file is 2026-12-08T00:22:14Z.

### DHT_smoke

On 8 Dec 2026 the laptop and the Pi joined the same phone hotspot. The Pi was `192.168.22.245`. The three boards were reflashed with that address and posted to a session named `DHT_smoke` on the Pi. `selftest_gateway.py` was run on the Pi and ended with `SELFTEST OK`. While zone 2 was silent, `queries.csv` recorded `sent`, `retry`, `retry` and `timeout_fail` at 00:40:12Z and again at 00:48:11Z. Those files are on the Pi. They check the wiring and the query timer. They are not a results session and they are not in this commit.

### DHT_quiet

`python3 dashboard/server.py --session DHT_quiet` was started on the Pi at about 2026-12-08T01:10Z, with health on, `n_f = 2` and `C_q = 0.05`. No heat, no fan and no unplugging. This recording is the normal-condition file for the DHT11 likelihood. It was still running when this repository was published, so the csv files are on the Pi and are not in this commit. `data/DHT_quiet/DATA.md` only marks the intent of the folder.

The labelled disturbance that the paper will replay has not been collected. It needs a new session. Use dry heat. Steam wets the DHT11 and pins the humidity. Unplug one zone for at least five minutes only after it is already at or above 30 °C and leave the heat on for that whole silence. Heat two zones at the same time once. If a window misses those conditions it stays unlabelled. Until that log exists, the results table in `overleaf/draft_results.tex` stays empty. The mug session above does not fill it.

`data/synthetic_from_one_sensor/` was built from a single sensor trace so the scheduler could be exercised before three nodes existed. Those rows are not a deployment.

## Code

`algorithm/belief.py` holds one filter per zone. A missed step predicts and increments `Δ`. A report updates `q`. `use_rh=False` drops the humidity term.

`algorithm/bajis.py` turns the beliefs into Wait, Query or Act.

`algorithm/replay_compare.py` runs the same rule, a threshold and a threshold plus a silence alarm over a stored log. `rh_guard` defaults to false, so a BME280 replay stays put when the humidity guard is added for the DHT11 files. `algorithm/ablation_nf.py` and `algorithm/cq_sweep.py` are the quiet-file sweeps. `algorithm/latency_vs_n.py` times the scheduler on the laptop as the zone count grows. `algorithm/simulate_multizone.py` is a sanity harness and is not paper evidence.

`dashboard/server.py` is the program on the Pi. `dashboard/static/index.html` is the page.

## Figures and the draft

`overleaf/fig_system_query_final.tex` is the system figure. `overleaf/fig_poweroff_template.tex` and `overleaf/fig_delay_template.tex` contain the 30 °C line and the 0.303 crossover and no measured series. `overleaf/FIGURES.md` says when a number is allowed into the paper.

`figures/latency_vs_n.csv` was timed on the laptop. The draft already records a separate one-zone measurement on the Pi of 0.25 to 0.55 ms, including the log write. A three-zone timing on the Pi has not been taken. `figures/cq_sweep_s1_quiet.csv` is the quiet BME280 sweep and can support one sentence. It is not a paper figure.
