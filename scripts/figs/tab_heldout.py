"""Regenerate held-out table stub (all TBD until score_night.py)."""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "overleaf" / "v2" / "tabs" / "tab_heldout.tex"


def git_hash() -> str:
    return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True).strip()


def main() -> None:
    h = git_hash()
    text = f"""% Auto-written by scripts/figs/tab_heldout.py (commit {h}). Numbers TBD until scoring.
\\begin{{table}}[!t]
\\centering
\\caption{{Held-out detection (primary). From \\texttt{{figures/heldout\\_results.csv}}.}}
\\label{{tab:heldout}}
\\setlength{{\\tabcolsep}}{{3pt}}
\\footnotesize
\\begin{{tabular}}{{@{{}}lcccc@{{}}}}
\\toprule
Policy & Miss (Wilson) & Delay med. & Acts/h & FD \\\\
\\midrule
Threshold & \\TBD & \\TBD & \\TBD & \\TBD \\\\
Thr.+wd2 & \\TBD & \\TBD & \\TBD & \\TBD \\\\
Periodic & \\TBD & \\TBD & \\TBD & \\TBD \\\\
Ours & \\TBD & \\TBD & \\TBD & \\TBD \\\\
\\bottomrule
\\end{{tabular}}
\\end{{table}}
"""
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    (ROOT / "overleaf" / "v2" / "figs" / "tab_heldout.txt").write_text(
        f"commit: {h}\noutput: {OUT}\n", encoding="utf-8"
    )
    print(f"wrote {OUT} commit={h}")


if __name__ == "__main__":
    main()
