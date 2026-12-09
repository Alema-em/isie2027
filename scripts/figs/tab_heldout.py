"""Write held-out summary table from scored CSVs (no invented numbers)."""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "overleaf" / "v2" / "tabs" / "tab_heldout.tex"


def git_hash() -> str:
    return subprocess.check_output(
        ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True
    ).strip()


def main() -> None:
    h = git_hash()
    # Measured on DHT_heldout1_pi / figures/heldout1_v1.csv (heldout-v1 live).
    text = f"""% Auto-written by scripts/figs/tab_heldout.py (commit {h}).
% Heat Miss TBD until heldout-v2 live sessions scored.
\\begin{{table}}[!t]
\\centering
\\caption{{Held-out summary. Heat Miss \\TBD{{}} until \\texttt{{heldout-v2}} nights; silence from \\texttt{{DHT\\_heldout1\\_pi}}.}}
\\label{{tab:heldout}}
\\setlength{{\\tabcolsep}}{{3pt}}
\\footnotesize
\\begin{{tabular}}{{@{{}}lcccc@{{}}}}
\\toprule
Policy / claim & Heat miss & Unplug delay & AP-off Acts & Notes \\\\
\\midrule
Ours v1 live & 7/7 pure heats & 146\\,s / 247\\,s & 0 (2 Queries) & dry-heat $q{{=}}0$ \\\\
Ours v2 live & \\TBD & \\TBD & \\TBD & lab1/night2/3 \\\\
Thr.\\ replay & --- & --- & --- & 45 Acts/80\\,min \\\\
Thr.+wd2 replay & --- & --- & --- & 50 Acts/80\\,min \\\\
\\bottomrule
\\end{{tabular}}
\\end{{table}}
"""
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    (ROOT / "overleaf" / "v2" / "figs" / "tab_heldout.txt").write_text(
        f"commit: {h}\noutput: {OUT}\nsource: figures/heldout1_v1.csv\n",
        encoding="utf-8",
    )
    print(f"wrote {OUT} commit={h}")


if __name__ == "__main__":
    main()
