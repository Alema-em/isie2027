# Synthetic multi-zone from one sensor set — DATA CARD

**Date:** 3 Dec 2026  
**Purpose:** Follow Sir’s instruction — use synthetic test data with one ESP/sensor set until Monday hardware pickup.

## What is real vs synthetic
| Piece | Status |
|---|---|
| Algorithm (belief + BAJIS shadow) | Real code, dry-run / replay |
| Single-zone T/RH source this run | **Generated stand-in** (BME280-like). Replace with live ESP+BME280 CSV when flashed. |
| Zones 2–3 | **Synthetic:** time-shift + offset + overlapping disturbance + silence gap on zone 3 |
| 3 physical nodes | **Not yet** — collect Monday from Sir |

## Settings
- Steps: 180 decision steps  
- Inspector busy \(K=3\)  
- Overlap window engineered in zones 2–3  
- Zone 3 silence gap (steps ~50–55) to mimic power-off  

## First numbers (this run)
- Budget-binding rate (steps with ≥2 eligible zones): **0.122** (22/180)  
- Actions: wait 732, defer 150, act 18  
- Scheduler latency on laptop: mean ~44 µs (not Pi yet)

## Files
- `single_zone_source.csv` — one-zone source  
- `synthetic_3zone_rx.csv` — expanded 3-zone receive stream  
- `shadow_decisions.csv` — BAJIS shadow decisions  
- `rx_log_replay.csv` — replay receive log  

## Next
1. Optional tonight: flash ESP32+BME280 and replace `single_zone_source.csv` with a real recording (`--from-csv`).  
2. Monday: collect extra ESP32 + humidity sensors; run real 3-zone Session 1.
