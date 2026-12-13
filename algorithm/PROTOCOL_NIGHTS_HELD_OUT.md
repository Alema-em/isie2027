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

## Online normal baseline (pre-registered 8 Dec night; implement Wed **before** `heldout-v1`)

**Motivation (measured, not tuned):** quiet replay at $p{=}0.3$, ten seeds: $41/51$ Acts are outside the gateway stall, all `\texttt{high_risk}`, with last reading $T\in[25,26]\,^\circ$C (warm room air). Fitted $f_0$ on one night is too narrow; ambient drift looks like an excursion. Correlated silence does not fix this.

**Rule (same family as online $\hat p$ and $(a,b)$):** each zone maintains its own normal $(\mu_{T,i},\sigma^2_{T,i})$ (and optionally RH) online.

| Knob | Locked value | Notes |
|------|--------------|-------|
| Learn when | $q < q_{\mathrm{freeze}}$ | **$q_{\mathrm{freeze}}=0.25$** |
| Freeze when | $q \ge q_{\mathrm{freeze}}$ | No update during suspected excursion / heat |
| Learning rate | $\alpha = 0.02$ | EMA: $\mu \leftarrow (1-\alpha)\mu + \alpha T$ on each delivered sample while learning |
| Variance | Welford/EMA with same $\alpha$ | |
| Minimum spread | $\sigma_{T,\min} = 1.5\,^\circ$C | Floor so one night cannot collapse the Gaussian |
| Maximum step | $\|\Delta\mu\| \le 0.5\,^\circ$C per update | Cap how fast the baseline can chase a slow heat ramp |
| Init | Current `belief_params.json` normal, or default $(26, 2^2)$ if unset | |
| RH channel | Same rule with $\sigma_{H,\min}=5$ | Optional; T is mandatory |

**Eval:** original BAJIS tables stay frozen (no baseline learning). Extension CSV on quiet + held-out nights shows FD with learning on. Do **not** change $\alpha$ / floors after seeing held-out numbers.

**Paper line:** the gateway learns each zone’s link reliability, drift rates, and normal baseline online.

## Node reporting rate (held-out nights)

**Once per minute** (one periodic POST per zone per decision step), not ~10 Hz / multi-packet bursts.

`DHT_drop03` showed that at ~10 packets/min, `--drop-p 0.3` still left ≥1 ingested sample almost every minute, so $\Delta$ stayed 0 and Query never ran. Held-out nights must exercise silence / Query; flash or configure nodes for **60 s** report period before night 2.

## Per night (60–90 min active + quiet tail)

New session folder each night: `DHT_night2`, `DHT_night3`, `DHT_night4` (never reuse).

### Scripted heat events (write order before starting; randomize with seed)

Target **6–8 dry-heat windows** across zones, times drawn with `random.Random(night_seed)` and written into that night’s `labels_plan.csv` **before** heat starts.

| # | Type | Spec |
|---|------|------|
| 6–8 | Dry heat | Heat one zone until T≥30 °C; hold 3–5 min; off; cool ≥2 min before next |
| 2–3 | Overlap | Two zones ≥30 °C together ≥2 min |
| 1 | Node unplug | Unplug one zone ≥5 min **while others still report**; heat optional |
| 1 | Gateway stop | Turn the Wi-Fi AP off ~5 min with `server.py` still running and nodes still up (a stopped process writes no decisions, so AP-off is the measurable shared outage). Log the window in `events.csv`. |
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

## Order (do not reorder)
1. ~~Pull `DHT_drop03`; live vs replay.~~ Done.  
2. ~~This protocol (+ baseline knobs + 1 pkt/min) committed **before** code.~~ Done (`390a134`).  
3. Wed: implement online normal baseline + correlated silence → tag **`heldout-v1`**.  
   - Code: `belief.py` (`learn_baseline`), `bajis.schedule(correlated_silence=…)`, live `server._expire` skip on `S≥2`, firmware POST once/min.  
   - Paper replay keeps `learn_baseline=False` and `correlated_silence=False`.  
4. Flash DHT11 nodes with 1 pkt/min firmware, then held-out nights on frozen tag only.

## heldout-v2 belief fix (pre-registered 10 Dec **before** code; Alema-approved)

**Measured failure on `DHT_heldout1_pi` (tag `heldout-v1`):** seven pure dry-heat windows reached Tmax≥37 °C with RHmin in ~3–10 %, yet live `max q = 0` and **0** belief Acts. Unplug→`failed_query` still worked. Reconstructing the online baseline showed `μ_T` rising during heats.

**Cause (mechanism, not a new fit):** the excursion likelihood still scores RH. Dry heat collapses RH while the fitted / default excursion RH mean stays high-ambient; the update does not raise q. Baseline freeze keys only on `q ≥ q_freeze`, so with q≈0 the EMA is allowed to chase the hot T into the normal model.

**Locked v2 rule (no other knob changes):**

| Change | Spec |
|--------|------|
| (a) Likelihood | Excursion vs normal Bayes update uses **T only** on every policy path (`use_rh=False` for the Gaussian likelihood). RH is used **only** by the existing saturation health rule (pegged RH drops the RH channel / health path — unchanged). |
| (b) Baseline freeze | Skip EMA update if `q ≥ q_freeze` **OR** `|T − μ_T| > 3 σ_T` (σ from current normal `var_t`). Existing α, σ_min, Δμ cap, `q_freeze=0.25` unchanged. |

**Acceptance (run before tagging `heldout-v2`):** dry heat 40 °C @ 10 % RH → Act within 2 steps; power-off still `failed_query` near step 9; all-zone silence → 0 Acts; slow +3 °C ramp → 0 `high_risk` Acts.

**Eval hygiene:** `DHT_heldout1_pi` scored under v1 stays the live v1 result. A v2 **replay** of that night is labelled **DEVELOPMENT / diagnostic only**. New live sessions on v2 only: `DHT_lab1`, `DHT_night2`, `DHT_night3`.

## heldout-v2.1 (pre-registered 10 Dec morning; Alema-approved STOP fix)

**Measured failure (DEVELOPMENT replay of `DHT_heldout1_pi` on tag `heldout-v2`):** zone-2 unplug `22:17–22:23Z` never received a `failed_query` Act; base live Act was at `22:21:07Z`. Heat Acts still worked.

**Diagnosis (step log 22:15–22:27Z, not correlated silence):** throughout the unplug, `m_t=1` (only z2 silent) and `network_fault=0`. No Query was issued on z2: online `p̂≈0.92` so `p_rep≈0.21` and `EVI∈[0.01,0.038] < C_q=0.05`, so `n_i` stayed 0 and the ladder never escalated. Root cause: `note_seq_gap` on a 60 s grid / multi-packet firmware (~12 packets/min) counted ~11 skipped seqs per minute as link losses and drove `p̂→1`. Coincidental single-minute gaps on a second zone would also have been enough to trip the old `S≥2` (any `Δ≥1`) network-fault rule and starve a real single-node unplug; that is a second, related hazard.

**Locked v2.1 rules (no other knob changes):**

| Change | Spec |
|--------|------|
| (a) Link `p̂` from seq gaps | One arrival may count **at most one** lost trial for skipped seqs (`losses = min(step-1, 1)`), plus the successful trial for the arrival. Matches the held-out 1 report / decision step contract; multi-packet firmware or minute-grid replay must not drive `p̂→1`. |
| (b) Network-fault / correlated silence | Active only if **all** zones are silent this step (`Δ≥1`), **or** at least two zones each have `Δ≥2` (missed ≥2 consecutive steps). A single coincidental one-minute gap on a neighbour must not suppress Query/Act on a true unplug. |

**Acceptance (run before tagging `heldout-v2.1`):**
1. Replay `DHT_heldout1_pi` (from_pi_final): both unplugs → `failed_query` Act within 5 min.
2. All zones silent 15 min → 0 Acts.
3. One zone silent + random single-minute gaps on another (1 report/min elsewhere) → still Act within 5 min on the silent zone.
4. 40 °C dry heat → Act within 2 steps.
5. Prior heldout-v2 acceptance tests still pass.

**Eval hygiene:** tag `heldout-v2` stays frozen historical; live session 2+ use **`heldout-v2.1`**. DEVELOPMENT replays of heldout1 must state the tag.

## heldout-v2.2 (pre-registered 13 Dec; Alema-approved)

**Measured failure (live `DHT_heldout2` on tag `heldout-v2.1`):** `dashboard/server.py` runs a decision step only inside `_maybe_step()`, which is called when a packet is ingested (and possibly from API requests). There is **no timer**. When all nodes are silent (Wi-Fi AP off), the gateway writes **no** decisions. Observed gap in `decisions.csv`: `23:33:31Z` → `23:47:54Z` (14.4 min) covering the whole AP-off window. Therefore “0 dispatches during the outage” on the live gateway is **not** evidence for the network-fault rule — the rule was never evaluated live. (heldout1 shows the same class of gaps inside AP-off.)

**Held-out timer replay (before this code change):** `scripts/figs/replay_heldout2_timer.py` on frozen `heldout-v2.1` already scores a 60 s grid whether or not packets arrive; that replay is labelled **held-out replay, timer-driven** and must not be confused with live packet-driven evidence.

**Locked v2.2 rule (no other change to rules or parameters):**

| Change | Spec |
|--------|------|
| Timer-driven decision step | A background **daemon thread** calls the existing decision step every **5 s**. `_maybe_step()` already rate-limits to `decision_s` (60 s). Hold `self.lock` the same way packet ingest does. No change to BAJIS / belief / network-fault / Query protocol / knobs. |

**Acceptance (before tagging `heldout-v2.2`):**
1. All nodes silent ≥10 min → `decisions.csv` still gets one row per zone per `decision_s` minute.
2. Prior `selftest_gateway.py` cases still pass (`SELFTEST OK`).
3. DHT_heldout1 / heldout2 **timer replays** unchanged (replay scripts import frozen tags; live timer does not alter them).

**Eval hygiene:** tags `heldout-v2.1` and earlier stay frozen. Live session 3+ use **`heldout-v2.2`**. Paper claims about Acts during a live AP-off require a v2.2 (or later) session.
