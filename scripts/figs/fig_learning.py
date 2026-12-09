"""p̂ illustration from drop03 CSV + latency inset from latency_vs_n.csv."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _style import OI, ROOT, apply_style, save  # noqa: E402

import matplotlib.pyplot as plt


def main() -> None:
    apply_style()
    drop = ROOT / "figures" / "drop03_live_vs_replay.csv"
    lat = ROOT / "figures" / "latency_vs_n.csv"
    inputs = [str(drop), str(lat)]
    fig, ax = plt.subplots(figsize=(3.5, 2.4))
    # Session-level p̂ points (not a full time series yet)
    if drop.is_file():
        rows = list(csv.DictReader(drop.open(newline="", encoding="utf-8")))
        zs, gap_p, rep_p = [], [], []
        for r in rows:
            zs.append(int(float(r["zone_id"])))
            gap_p.append(float(r["seq_gap_p_hat_from_rx"]))
            rep_p.append(float(r["replay_p_hat"]))
        ax.plot(zs, gap_p, "o-", color=OI["blue"], ms=4, label=r"seq-gap $\hat p$ (live)")
        ax.plot(zs, rep_p, "s--", color=OI["vermillion"], ms=4, label=r"replay $\hat p$")
        ax.axhline(0.3, color="0.5", ls=":", lw=0.8, label="ingress drop-p=0.3")
    ax.set_xlabel("zone")
    ax.set_ylabel(r"$\hat p$")
    ax.set_xticks([1, 2, 3])
    ax.legend(frameon=False, loc="best")

    # inset latency
    if lat.is_file():
        ns, means = [], []
        for r in csv.DictReader(lat.open(newline="", encoding="utf-8")):
            ns.append(int(r["N"]))
            means.append(float(r["mean_us"]))
        iax = ax.inset_axes([0.55, 0.15, 0.4, 0.4])
        iax.plot(ns, means, "-o", color=OI["green"], ms=2.5, lw=0.8)
        iax.set_xlabel(r"$N$", fontsize=6)
        iax.set_ylabel(r"µs", fontsize=6)
        iax.tick_params(labelsize=5)
        iax.set_title("schedule()", fontsize=6)
    fig.tight_layout()
    save(fig, "fig_learning", inputs)
    plt.close(fig)


if __name__ == "__main__":
    main()
