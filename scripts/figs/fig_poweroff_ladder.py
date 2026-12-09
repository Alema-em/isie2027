"""Power-off ladder from DHT_heat live CSVs (overleaf/poweroff or figures/poweroff)."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _style import OI, OUT, ROOT, apply_style, save  # noqa: E402

import matplotlib.pyplot as plt


def load_xy(path: Path, x: str, y: str) -> tuple[list[float], list[float]]:
    xs, ys = [], []
    with path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            xs.append(float(row[x]))
            ys.append(float(row[y]))
    return xs, ys


def main() -> None:
    apply_style()
    base = ROOT / "overleaf" / "poweroff"
    if not (base / "reading.csv").is_file():
        base = ROOT / "figures" / "poweroff"
    inputs = [
        str(base / "reading.csv"),
        str(base / "belief.csv"),
        str(base / "q_sent.csv"),
        str(base / "q_timeout.csv"),
        str(base / "act_ours.csv"),
    ]
    fig, (ax0, ax1) = plt.subplots(2, 1, figsize=(3.5, 3.0), sharex=True)
    sx, sy = load_xy(base / "reading.csv", "step", "T")
    ax0.plot(sx, sy, color=OI["blue"], lw=1.0, marker="o", ms=2.5, label="window-mean T")
    ax0.axhline(30, color="0.4", ls="--", lw=0.7)
    ax0.axvspan(5, 11, color="0.75", alpha=0.35, label="unplug")
    ax0.set_ylabel(r"$T$ ($^\circ$C)")
    ax0.legend(loc="upper right", frameon=False)

    bx, bq = load_xy(base / "belief.csv", "step", "q")
    _, bd = load_xy(base / "belief.csv", "step", "delta")
    ax1.plot(bx, bq, color=OI["vermillion"], lw=1.0, label=r"$q$")
    ax1.set_ylabel(r"$q$")
    ax1b = ax1.twinx()
    ax1b.step(bx, bd, where="post", color=OI["green"], lw=0.9, label=r"$\Delta$")
    ax1b.set_ylabel(r"$\Delta$")
    # markers
    for path, marker, color, lab in (
        (base / "q_sent.csv", "^", OI["orange"], "query"),
        (base / "q_timeout.csv", "x", OI["vermillion"], "timeout"),
        (base / "act_ours.csv", "s", OI["green"], "Act"),
    ):
        if path.is_file():
            with path.open(newline="", encoding="utf-8") as f:
                xs = [float(r["step"]) for r in csv.DictReader(f)]
            if xs:
                ax1.scatter(
                    xs, [0.05] * len(xs), marker=marker, c=color, s=18, zorder=5, label=lab
                )
    ax1.set_xlabel("decision step (60 s)")
    ax1.set_xlim(0, 15)
    ax1.legend(loc="upper left", frameon=False, ncol=2)
    fig.tight_layout()
    save(fig, "fig_poweroff_ladder", inputs)
    plt.close(fig)


if __name__ == "__main__":
    main()
