"""Regenerate overleaf/v2/tabs/tab_sessions.tex (structural; held-out duration TBD)."""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "overleaf" / "v2" / "tabs" / "tab_sessions.tex"


def git_hash() -> str:
    return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True).strip()


def main() -> None:
    h = git_hash()
    text = f"""% Auto-written by scripts/figs/tab_sessions.py (commit {h}). Do not hand-type numbers.
\\begin{{table}}[!t]
\\centering
\\caption{{Sessions (roles). Held-out duration filled after the night ends.}}
\\label{{tab:sessions}}
\\setlength{{\\tabcolsep}}{{3pt}}
\\begin{{tabular}}{{@{{}}llll@{{}}}}
\\toprule
Session & Role & Duration & Notes \\\\
\\midrule
\\texttt{{DHT\\_quiet}} & development quiet & overnight & live FD$=0$; replay FD from narrow $f_0$ \\\\
\\texttt{{DHT\\_heat}} & development heat & $\\sim$26 min grid & live power-off ladder \\\\
\\texttt{{DHT\\_drop03}} & development loss & 52.4 min & multi-pkt/min masked Query \\\\
\\texttt{{DHT\\_heldout1}} & held-out & \\TBD & tag \\texttt{{heldout-v1}} \\\\
\\bottomrule
\\end{{tabular}}
\\end{{table}}
"""
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    (ROOT / "overleaf" / "v2" / "figs" / "tab_sessions.txt").write_text(
        f"commit: {h}\noutput: {OUT}\n", encoding="utf-8"
    )
    print(f"wrote {OUT} commit={h}")


if __name__ == "__main__":
    main()
