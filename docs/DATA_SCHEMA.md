# Data schema (SQLite per session + CSV export)

## Tables

### zones
`zone_id, location, goods_class, T_limit, RH_limit, ell_table_id, priority_w`

### nodes
`node_id, zone_id, mac, firmware_git, sensor, gpio_pin, wiring_photo_ref`

### device_log
`node_id, seq, device_ts, T, RH, read_ok`

### rx_log
`rx_ts, node_id, seq, device_ts, T, RH, rssi, dup, qos`

### events
`event_id, zone_id, start_ts, end_ts, type, operator, notes`

### manual_checks
`ts, zone_id, ref_T, ref_RH, dht_T, dht_RH, checker`

### decisions
`run_id, step, zone_id, delta, q, pi, L_act, L_wait, L_defer, G, G_F, d, action, latency_us`

### runs
`run_id, git_commit, params_json, loss_model, seed, live_or_replay, created_at`

## Join rule
`device_log` ⋈ `rx_log` on `(node_id, seq)` → empirical packet loss / delay.

## Folder layout
```
data/
  SESSION_S1_YYYYMMDD/
    session.sqlite
    export/*.csv
    photos/
    DATA_CARD.md
  SESSION_S2_...
  SESSION_S3_...
```
