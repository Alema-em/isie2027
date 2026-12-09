"""Placeholder outage figure until DHT_heldout1 AP-off windows are scored."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _style import OI, ROOT, apply_style, save  # noqa: E402

import matplotlib.pyplot as plt


def main() -> None:
    apply_style()
    held = ROOT / "data" / "DHT_heldout1" / "events.csv"
    fig, ax = plt.subplots(figsize=(3.5, 2.0))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    ax.text(
        0.5,
        0.55,
        "Placeholder: Acts during AP-off\n"
        "(BAJIS gateway_or_link_fault vs watchdog)\n"
        "Fill after DHT_heldout1 scoring.",
        ha="center",
        va="center",
        fontsize=8,
        color=OI["blue"],
    )
    ax.text(0.5, 0.15, f"waiting on {held.name}", ha="center", fontsize=7, color="0.4")
    fig.tight_layout()
    save(fig, "fig_outage", [str(held)])
    plt.close(fig)


if __name__ == "__main__":
    main()
