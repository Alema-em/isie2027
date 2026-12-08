# Query-before-dispatch (ISIE decision lock)

**Title stays inspection-centric.** Optional subtitle: *with Query-before-Dispatch*.

## Action ladder

| Action | Meaning | Cost |
|---|---|---|
| **Wait** | Belief fresh enough / calm | ELL wait |
| **Query** | Buy a fresh reading (information only) | \(C_{\mathrm{query}}=0.05\) (not weight-scaled; not in ELL) |
| **Act** | Dispatch inspector | ELL act; busy \(K\) steps |

Query does **not** clear an excursion. It only changes what you know (EVI).

## EVI rule

\[
\mathrm{EVI}(q,w,p_{\mathrm{reply}})=p_{\mathrm{reply}}\big(\min\{\ell(\mathrm{Wait},q),\ell(\mathrm{Act},q)\}-\text{informed min}\big)
\]

\(p_{\mathrm{reply}}=1-\hat p^{r+1}\). Query when stale (\(\Delta\ge 1\)), not already queried since last obs, \(\mathrm{EVI}>C_{\mathrm{query}}\), and not in failed-query streak. Prefer **Query-before-Act** when Act is selected but Query is still informative.

## Silence / fault

- Timeout ≈ **10 s**, **r = 2** retries (3 attempts), inside the 60 s step.
- Fault evidence only after full protocol fails → `query_fail_streak++` → Act reason `failed_query`.
- False-fault rate ≈ \(p^{r+1}\) (e.g. \(0.3^3\approx 3\%\)); report separately from missed excursions.

## Baselines

- Threshold **without** Query (status quo); optional threshold+stale-Query variant.
- Periodic polling every \(m\) steps + Act on freshest over-limit; sweep \(m\) for matched query rates.
- Headline: threshold vs belief+Query at fixed inspector budget; also matched query-rate vs periodic.

## Replay / paper story

Duty-cycle: **one MQTT report per 60 s step**, then Bernoulli / Gilbert loss. Firmware keeps **Serial sample every 5 s** (ground truth) and publishes MQTT every `REPORT_PERIOD_MS=60000` plus immediately on Query. Measured S1 hotspot loss (~0 / 10.5 h) is a separate fact. Age/Query/silence matter under duty-cycle, burst loss, or dropout.

**False Act at high loss:** `query_fail_act_threshold=2` (two consecutive failed protocols ≈ \(p^{2(r+1)}\)). Report delay cost on S3 power-off.

**Replay eval:** fit threshold limits on the first half of S1; evaluate on the second half.

## Artifacts

- `algorithm/bajis.py` — EVI Query
- `pi/shadow_gateway.py` — pending qid, retries, `queries.csv`, `cause`/`qid` on rx
- `overleaf/fig_system_query_final.tex` — Sir-facing schematic only (older figs in `overleaf/_discarded/`)
- `overleaf/draft_*.tex` + `references_query.bib` — writing pass
- `algorithm/replay_compare.py` — S1 quiet false rates under lossy duty-cycle
