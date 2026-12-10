# Operator console (display-only)

Large-type operator view for the zone inspection gateway. **Read-only** — it never POSTs telemetry, settings, or session commands, and does not touch `algorithm/` or `dashboard/server.py`.

## Live mode

1. Keep the Pi gateway running as usual (do not restart it for this console).
2. Open `console/index.html` in a browser, or serve it locally:
   ```bash
   python -m http.server 8766 --directory console
   ```
3. Set **Gateway URL** to the Pi (default `http://192.168.22.245:8080`) and click **Live**.
4. The page polls `GET /api/state` only.

## Replay mode

Reconstruct `/api/state` from a finished session’s `rx_log.csv` + `decisions.csv`:

```bash
# from repo root
python console/replay_server.py data/DHT_heldout1_pi/from_pi --speed 30
```

Open http://127.0.0.1:8765/

Useful controls:

- **Seek UTC** — jump to a wall-clock instant (e.g. `2026-12-09T21:13:30Z` unplug Act, `2026-12-09T21:44:00Z` AP-off recovery gap).
- **Speed** — 1× / 10× / 30× / 60× via the UI or `--speed`.
- **Play/Pause** — freeze for screenshots.

```bash
# start paused at the unplug Act
python console/replay_server.py data/DHT_heldout1_pi/from_pi --speed 30 --seek 2026-12-09T21:13:30Z
```

## What the operator sees

| Region | Meaning |
|--------|---------|
| Inspector bar | Free (green) or busy at Zone *k* with minutes left (`Act` time + `K` steps) |
| Queue | Zones with latest `G > 0`, ranked |
| Zone cards | Plain-English action + reason from decision fields + latest reading |
| Network banner | Shown when ≥2 zones are silent in the same step |
| Temperature chart | 30 °C limit; Act ★ / Query ▲; Okabe–Ito colours |
| Decision log | Latest first; **Export CSV** |

Baseline μ±σ band and link `p̂` are shown only if the live API exposes them (current gateway snapshot does not).

## Screenshots

Replay screenshots for the paper / lab notes go in `console/screens/` (not committed):

- `console_unplug.png` — ~21:13:30Z Zone 1 Act `failed_query`
- `console_outage.png` — ~21:44Z multi-zone silence after Wi-Fi AP off

```bash
python console/replay_server.py data/DHT_heldout1_pi/from_pi --seek 2026-12-09T21:13:30Z --speed 1
# then capture 1600×900, seek to 21:44:00Z for the second frame
```

## Hard rules

- New files under `console/` only.
- Tags `heldout-v1` / `heldout-v2` stay frozen.
- Do not SCP over a live `device_serial.log` or edit session raw CSV/JSONL.
