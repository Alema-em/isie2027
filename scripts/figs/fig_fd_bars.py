"""Quiet FD bars from figures/dht_quiet_fd_policies.csv (fixed baseline).

Learning-on bars are left empty until ext_quiet_fd_learning.csv exists.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _style import OI, ROOT, apply_style, save  # noqa: E402

import matplotlib.pyplot as plt
import numpy as np


def main() -> None:
    apply_style()
    path = ROOT / "figures" / "dht_quiet_fd_policies.csv"
    rows = list(csv.DictReader(path.open(newline="", encoding="utf-8")))
    # Prefer p in {0, 0.3}
    want = {0.0, 0.3}
    by = {}
    for r in rows:
        p = float(r["p_loss"])
        if p not in want:
            continue
        pol = r["policy"]
        by.setdefault(p, {})[pol] = (
            float(r["fd_mean"]),
            float(r["fd_min"]),
            float(r["fd_max"]),
        )
    policies = ["bajis", "threshold", "threshold+wd2", "periodic_m4"]
    labels = ["BAJIS", "Thr", "Thr+wd2", "Periodic"]
    colors = [OI["blue"], OI["sky"], OI["orange"], OI["green"]]
    x = np.arange(len(policies))
    width = 0.35
    fig, ax = plt.subplots(figsize=(3.5, 2.4))
    for i, p in enumerate(sorted(want)):
        means = [by.get(p, {}).get(pol, (0, 0, 0))[0] for pol in policies]
        yerr = [
            [
                by.get(p, {}).get(pol, (0, 0, 0))[0] - by.get(p, {}).get(pol, (0, 0, 0))[1]
                for pol in policies
            ],
            [
                by.get(p, {}).get(pol, (0, 0, 0))[2] - by.get(p, {}).get(pol, (0, 0, 0))[0]
                for pol in policies
            ],
        ]
        ax.bar(
            x + (i - 0.5) * width,
            means,
            width,
            yerr=yerr,
            color=colors,
            alpha=0.85 if i == 0 else 0.55,
            edgecolor="0.2",
            linewidth=0.4,
            label=f"p={p:g} fixed $f_0$",
            error_kw={"lw": 0.6, "capsize": 2},
        )
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=15)
    ax.set_ylabel("false dispatches")
    ax.set_title("DHT_quiet (dev); learning-on = later")
    ax.legend(frameon=False, loc="upper left")
    fig.tight_layout()
    save(fig, "fig_fd_bars", [str(path)])
    plt.close(fig)


if __name__ == "__main__":
    main()
