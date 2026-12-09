"""Shared IEEE single-column figure style (Okabe–Ito)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import matplotlib as mpl
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "overleaf" / "v2" / "figs"
OUT.mkdir(parents=True, exist_ok=True)

# Okabe–Ito
OI = {
    "orange": "#E69F00",
    "sky": "#56B4E9",
    "green": "#009E73",
    "yellow": "#F0E442",
    "blue": "#0072B2",
    "vermillion": "#D55E00",
    "purple": "#CC79A7",
    "black": "#000000",
}


def git_hash() -> str:
    try:
        return (
            subprocess.check_output(
                ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True
            ).strip()
        )
    except Exception:
        return "unknown"


def apply_style() -> None:
    mpl.rcParams.update(
        {
            "font.size": 8,
            "axes.labelsize": 8,
            "xtick.labelsize": 7,
            "ytick.labelsize": 7,
            "legend.fontsize": 7,
            "figure.figsize": (3.5, 2.4),
            "figure.dpi": 120,
            "savefig.dpi": 300,
            "pdf.fonttype": 42,
            "axes.linewidth": 0.6,
        }
    )


def save(fig: plt.Figure, stem: str, inputs: list[str]) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    pdf = OUT / f"{stem}.pdf"
    txt = OUT / f"{stem}.txt"
    h = git_hash()
    fig.savefig(pdf, bbox_inches="tight", metadata={"Title": stem, "Subject": f"commit {h}"})
    txt.write_text(
        f"stem: {stem}\ncommit: {h}\ninputs:\n"
        + "\n".join(f"  - {p}" for p in inputs)
        + "\n",
        encoding="utf-8",
    )
    print(f"wrote {pdf}  commit={h}")
    for p in inputs:
        print(f"  input: {p}")
    return pdf
