# ISIE 2027 — One-page technical spec (Query-before-dispatch lock)

**Deadline:** 15 Dec 2026. **Pages:** ~6.  
**Title:** inspection-centric; optional subtitle *with Query-before-Dispatch*.  
**Claim:** belief-guided Wait/Query/Act on the Pi vs threshold gateway at the same inspector budget; also vs periodic polling at matched query rates. Full lock: `docs/QUERY_BEFORE_DISPATCH.md`.

## 1. Setup
- N=3 zones (electronics / paper / supplies), weights \(w=(1.5,1.0,0.7)\).
- ESP32 + sensor → MQTT QoS 0 → Raspberry Pi (weekend plumbing: BME280; paper likelihoods: DHT11 after Monday).
- Serial sample ~5 s (ground truth); **MQTT report 1/60 s + immediate on Query**; decision step 60 s.
- Labels: 60 s window mean vs zone T/RH limits (fit first half S1, eval second half).
- Ground truth: event log + reference-meter checks.

## 2. Actions
| Action | Meaning | Cost / budget |
|---|---|---|
| **Act** | Dispatch inspector | ELL Act; uses \(B_t\); busy \(K\) steps; on completion reveal \(c\), clear excursion, reset belief |
| **Query** | Buy a fresh reading (EVI; not a fix) | \(C_q=0.05\) (not weight-scaled; **not** in ELL) |
| **Wait** | Nothing | ELL Wait |

Shadow mode: log would_act / would_query; **do not** reset belief on shadow Act.

## 3. Loss \(\ell\) (dimensionless; 1 inspection = 1.0)
Act: \((1.0,\,0.2)\) | Wait: \((0.0,\,2.5)\) for \((c=0,\,c=1)\).  
Query is **not** in \(\ell\). Sweep \(C_q\in\{0.02,0.05,0.1,0.2\}\).

## 4. Belief (Pi)
- Valid window mean → predict-then-Bayes; \(\Delta\leftarrow 0\); store \(q\) at last obs.
- Miss (no valid packet or `read_ok=0`) → predict; age++.
- Silence / failed Query protocol: streak ≥ `query_fail_act_threshold=2` → escalate toward Act.
- Fit likelihoods and \(a_i,b_i\) from labelled sessions (S2 fit / S3 holdout when available).

## 5. BAJIS
\(G\) from expected Wait/Act loss + horizon exposure + silence; fairness \(G^F\).  
Query when stale (\(\Delta\ge 1\)), \(\mathrm{EVI}>C_q\), and streak not exhausted.  
Query-before-Act: if the top eligible zone can Query, Query it and give Act to the next non-queryable eligible zone (do not waste \(B_t\)).  
Protocol: timeout 10 s, \(r=2\) retries; false-fault ≈ \(p^{r+1}\) per protocol.

## 6. Baselines
1. Threshold gateway **without** Query (status quo)
2. Threshold + query-on-stale
3. Periodic polling every \(m\) steps + Act rule (matched query-rate sweeps)
4. Optional space permitting: Max-q / round-robin / Oracle under \(B_t=1\)

## 7. Metrics
Quiet false-fault / false-dispatch under duty-cycled lossy replay; detection delay; query rate vs \(C_q\); power-off delay; Brier + reliability; Pi latency vs \(N\); budget-binding rate.

## 8. Sir-facing figure
`overleaf/fig_system_query_final.tex` only. Do **not** send v2/v3/multizone Defer figures.
