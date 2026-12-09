# DHT_heldout1_pi

- Gateway: Raspberry Pi @ 192.168.22.245 (fresh Raspberry Pi OS Imager flash 10 Dec ~00:40 local)
- Code tag: `heldout-v1` (`828ef68`)
- Session: `DHT_heldout1_pi` (not `DHT_heldout1` — laptop folder was empty pre-start)
- Heat source: hair dryer (dry heat until T≥30 °C)
- Window: scripted events ~01:10–02:23 local 10 Dec 2026 (UTC 21:10–22:23 9 Dec)
- Schedule seed (operator checklist): `246279140`; events run ASAP with actual UTC logged (not strict clock)

## Events completed (see events.csv)

| UTC | Kind | Zone | Note |
|---|---|---|---|
| 21:10–21:16 | dry_heat + heat_unplug | 1 | heat_for_overlap |
| 21:22–21:25 | dry_heat | 1 | heat_7 |
| 21:32–21:35 | dry_heat | 3 | heat_5 |
| 21:38–21:47 | gateway_stop | AP | wifi_ap_off (~9 min wall clock to full reconnect) |
| 21:50–21:53 | dry_heat | 3 | heat_1 |
| 21:54–21:58 | dry_heat | 1 | heat_2 |
| 22:04–22:07 | dry_heat | 1 | heat_3 |
| 22:09–22:12 | dry_heat | 3 | heat_6 |
| 22:13–22:16 | dry_heat | 1 | heat_4 |
| 22:17–22:23 | node_unplug | 2 | unplug_no_heat |

Raw logs are append-only on the Pi under `~/isie2027/data/DHT_heldout1_pi/`.
Laptop mirror: pull with scp; never overwrite Pi raw files with laptop stubs.

## Notes

- Pi Wi-Fi failed on old SD; re-imaged same card; nodes already pointed at `.245`.
- Gateway restarted once mid-session (~02:03) when :8080 died; same `--session DHT_heldout1_pi` (append continues).
- `events.csv` was rebuilt once after an accidental truncate; final file has 22 event rows + header; `events.csv.bak` on Pi.

## Score (`figures/heldout1_v1.csv`, script `scripts/score_heldout_session.py`)

- `rx_log.csv` contained **1213 NUL bytes**; stripped copy at `figures/rx_log_nulstripped.csv`.
- Dry heat (7/8 pure heats): **Tmax 37–44 °C, RHmin ~3–10 %, max q = 0, Act = 0** (all missed for belief/high_risk).
- Overlap heat+unplug z1: Act at **+146 s** (`failed_query`), not a heat belief Act.
- Node unplug z2: Act at **+247 s** (`failed_query`); extra z2 `failed_query` Act at 22:24:10Z after replug (counted in quiet-tail FD).
- AP-off window: **0 Acts**, **2 Queries** (stale) among 9 decisions — not a clean zero-Query outage.
- Quiet tail after last event (~4 min in this pull): **1 Act** (late z2), acts/h inflated by short window.
- Reconstructed online `mu_t` (v1 replay): z1 21.31→26.30, z2 21.34→22.26, z3 21.33→24.99 — baseline moved during heats.
- Baseline replay on same RX grid (K=3 budget): threshold 45 Acts / 80 min; threshold+wd2 50; periodic_m4 45 Acts + 48 Queries.

**Diagnosis (approved, not tuned on this night):** live likelihood still uses RH; dry heat drives RH far from any excursion/normal RH mean while baseline freeze keys only on q, so q stays ~0 and `mu_t` can chase heat. Fix pre-registered as **heldout-v2** in `PROTOCOL_NIGHTS_HELD_OUT.md` (T-only excursion likelihood; freeze baseline on |T−μ_T|>3σ_T or q≥q_freeze).
