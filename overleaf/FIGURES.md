# Figures — what is real, what is a template, what must not be used

At most three figures in the paper. Templates below are NOT `\input` by the paper yet.

| # | File | Status | Source of data |
|---|---|---|---|
| 1 | `overleaf/fig_system_query_final.tex` | **Real, final.** Architecture figure for Sir and the paper. Unchanged in this pass. | none (diagram) |
| 2 | `overleaf/fig_poweroff_template.tex` | **TEMPLATE, no data.** Full width (`figure*`), four stacked panels sharing the x-axis (decision steps): window-mean T with the 30 °C limit, belief q with the Wait/Act crossover (0.303, from ℓ), belief age Δ, and the gateway's decisions (query sent, retry, timeout, Act with reason; Acts of threshold and threshold + watchdog for comparison). | Fill **only** from the Pi disturbance block: one zone unplugged ≥ 5 min while its heat stays on. Series from that session's `rx_log.csv`, `decisions.csv` and `queries.csv`, plus heat and unplug windows from its event log. |
| 3 | `overleaf/fig_delay_template.tex` | **TEMPLATE, no data.** One column. Detection delay vs query rate. Curves reserved: Wait/Query/Act (ours, C_q swept), periodic polling (m swept to matched rate), threshold (one point), threshold + watchdog (one point per T_wd). | Fill **only** from replay of the Pi block, with the same busy inspector for every policy, excursions counted once per labelled run, queries returning the real reading with probability 1 − p, and the same seeds for every policy. |

The only lines drawn in the templates are configuration constants (30 °C limit, q = 0.303 crossover) and empty axes. No data point, curve or shaded window is filled in. Each template carries a "TEMPLATE — no data" watermark; delete it and the `[One-sentence caption once data exist.]` placeholder when filling.

## Allowed elsewhere, not as a figure
- `figures/latency_vs_n.csv` / `fig_latency_vs_n.png`: a **laptop** timing. One sentence at most, labelled "laptop". Not a paper figure. The Pi number comes from a Pi run.
- `figures/cq_sweep_s1_quiet.csv`: may support one sentence (BME280 bring-up, query rate flat for C_q ≤ 0.1, drop at 0.2). Not a figure. The C_q claim stays the closed form in `draft_system.tex`.
- The DHT_disturb event log (`data/DHT_disturb/DATA.md`, the event table in `draft_experiments_plan.tex`): a measured development session. A table is fine; no policy-comparison figure, and no plot of its live `decisions.csv` (that receiver had no query retries).

## Must NOT be used anywhere
- `figures/fig_cq_sweep_INVALID_panelB.png.bak` and `figures/cq_sweep_synth_delay.csv` (excursion re-open bug, unequal inspector budget, queries that return nothing).
- Anything in `overleaf/_discarded/` (old Defer/multizone figures, earlier v2/v3 system figures).

## Preamble the templates need
```latex
\usepackage{pgfplots}\pgfplotsset{compat=1.17}
\usepgfplotslibrary{groupplots}
\usetikzlibrary{arrows.meta}
```
Both templates compile together in a two-column test document with no errors or overfull boxes. Colours are Okabe–Ito; every series also differs by marker or dash, so they stay distinguishable in grayscale.
