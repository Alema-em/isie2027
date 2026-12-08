# Experiment protocol — 3-zone ISIE testbed

## Hardware per zone
- ESP32 + DHT11 (temperature + RH)
- Local sequence number + device timestamp
- MQTT publish to Pi (QoS 0 so losses are visible)
- On-device log when possible (seq, T, RH, read_ok)

## Network
- Prefer phone hotspot / travel router (campus Wi-Fi client isolation often breaks MQTT)
- Broker: Mosquitto on Raspberry Pi
- Topics: `zone/{i}/telemetry` (commands optional; shadow mode does not require actuation)

## Sessions
| Session | Purpose | Script |
|---|---|---|
| S1 | Baseline + calibration + first contention | Stable period, then **overlapping** disturbances on ≥2 zones, plus **one deliberate node power-off** mid-disturbance |
| S2 | Contention / silence | More overlapping events; optional Gilbert-style duty gaps |
| S3 | Held-out | Different day/time; replay + optional live shadow BAJIS |

## Must-have events in S1
1. Overlapping heater/steam (or box) on two zones  
2. Unplug / power-off one node while its zone is still disturbed (silence / dropout figure)  
3. Manual reference-meter spot checks  

## Pi: shadow mode (Session 1)
Timer every 60 s:
1. Per zone: update or predict belief + age  
2. Run BAJIS (\(B_t=1\), `inspect_duration_K` from Sir; default 1)  
3. Log decision row + `latency_us` + `multi_eligible` flag  
4. **Do not** drive actuators yet — log only  

This gives raw traces for replay **and** “runs on the Pi” latency evidence in one session.

## Success metrics for “BAJIS ≠ round-robin” (on real replay)
- Budget-binding rate: fraction of steps with ≥2 eligible zones (need meaningfully > ~5%)  
- Disagreement vs RR / Max-q on contention steps with top-two \(q\) gap ≥ 0.05  
- Priority-weighted time-to-inspection at matched Act rate  
- Silence test: powered-off node escalated by BAJIS, not by RR  

## Replay (offline)
Same Python package over `rx_log` with injected loss masks; sweep \(K\) once Sir answers decision 6.
