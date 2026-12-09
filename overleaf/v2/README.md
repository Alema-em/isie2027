# Paper v2 (ISIE 2027 rewrite)

- `main.tex` — IEEEtran conference skeleton (no JITAI material). Held-out numbers are `\TBD`.
- `figs/` — matplotlib PDFs + `.txt` sidecars (inputs + commit hash).
- `tabs/` — session / held-out tables.
- Structure follows `docs/PLAN_9DEC_NIGHT.md`.

Compile on a machine with TeX (not available in this agent environment):
```bash
cd overleaf/v2
latexmk -pdf main.tex
# or: tectonic main.tex
```

Regenerate figures:
```bash
python scripts/figs/fig_poweroff_ladder.py
python scripts/figs/fig_fd_bars.py
python scripts/figs/fig_outage.py
python scripts/figs/fig_learning.py
python scripts/figs/tab_sessions.py
python scripts/figs/tab_heldout.py
```
