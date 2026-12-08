# Scripted multi-night protocol (held-out evaluation)

**Committed before Wed–Fri runs.** Do not change labels, knobs, or this script after night 1 starts.
Code hash / knobs frozen from commits through `6a81b46` + live p̂ fix: health on, `n_f=2`, `C_q=0.05`, `K=3`. Fit belief Gaussians only on nights already collected (`DHT_quiet` first half, `DHT_disturb`); **do not refit** on new nights.

## Framing
- Original BAJIS tables (harness-fixed) stay in the paper as the first case study.
- New nights = **held-out** results.
- Correlated-silence rule (below) is an **extension**: implement only after this file is committed; evaluate on held-out data, not by retuning on `DHT_quiet`.

## Correlated-silence rule (pre-registered; implement after commit)

**At decision step t:** let `S` = number of zones with no valid report in the current decision window.

- If `S >= 2` (shared infrastructure suspicion):  
  - Do **not** increment any zone’s failed-query streak from this step’s Query timeouts attributed to simultaneous miss.  
  - Do **not** issue Act with reason `failed_query` / `silent` solely from this correlated miss.  
  - Log reason `gateway_or_link_fault` (or Wait) once per step.  
- If `S == 1`: existing ladder (Query then Act after `n_f` failed protocols). This is the live power-off case.
- Single-zone miss while others report is never treated as correlated.

Baselines (threshold / watchdog / periodic) are **not** given this rule (they still dispatch on gaps).

## Per night (60–90 min active + quiet tail)

New session folder each night: `DHT_night2`, `DHT_night3`, `DHT_night4` (never reuse).

### Scripted heat events (write order before starting; randomize with seed)

Target **6–8 dry-heat windows** across zones, times drawn with `random.Random(night_seed)` and written into that night’s `labels_plan.csv` **before** heat starts.

| # | Type | Spec |
|---|------|------|
| 6–8 | Dry heat | Heat one zone until T≥30 °C; hold 3–5 min; off; cool ≥2 min before next |
| 2–3 | Overlap | Two zones ≥30 °C together ≥2 min |
| 1 | Node unplug | Unplug one zone ≥5 min **while others still report**; heat optional |
| 1 | Gateway stop | Stop `server.py` ~5 min while nodes still up; restart same session name only if append-only safe — prefer **new** session after restart with note in DATA.md |
| 1 | Heat + unplug | Heat on, then unplug that zone ≥5 min with heat still on (repeat of DHT_heat claim) |

Event order: shuffle the list with `night_seed`, commit/write `labels_plan.csv`, then execute in that order only.

### Night seeds (fixed)
| Night | Session | night_seed |
|-------|---------|------------|
| 2 | `DHT_night2` | 20261210 |
| 3 | `DHT_night3` | 20261211 |
| 4 | `DHT_night4` | 20261212 |

## Metrics (same scripts, held-out only)
Miss / delay / FD / Acts/h / query rate; per-event table; mean ± 95% CI over events (and over loss seeds for injected-loss rows).  
Correlated-silence extension: count Acts during gateway-stop window for BAJIS vs baselines.

## Intel Berkeley (daytime, ~3–4 h) — honest scope
Public 54-mote lab trace (T/RH/light/voltage, ~2004). **Not** for detection claims (no inspector labels). Use for:
- Does online `p̂` track per-mote delivery ratio?
- Do escalations concentrate on motes that later die vs bursty links?
- Scheduler cost / query load at N≈54 (check usable motes first; may be <54).

One paragraph + one figure max.

## Sir note
Evaluation is growing through Fri: held-out nights + optional Intel scaling paragraph. Expect new tables after the 12th; frozen code hash from before night 2.

## Tonight
1. Finish / pull `DHT_drop03`; live vs replay compare.  
2. This protocol committed.  
3. Correlated-silence: implement only after this commit; do not score it on `DHT_quiet` as the design set.
