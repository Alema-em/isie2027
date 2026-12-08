"""Synthetic Pi-side decision latency vs number of zones N.

Times bajis.schedule() only (the hot path). Not wall-clock MQTT.
Writes figures/latency_vs_n.csv and optional PNG.
"""

from __future__ import annotations

import argparse
import csv
import statistics
import time
from pathlib import Path

from bajis import BajisConfig, GatewayRuntime, ZoneConfig, ZoneState, schedule

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "figures"


def zones_n(n: int) -> list[ZoneConfig]:
    # cycle the paper weights
    weights = [1.5, 1.0, 0.7]
    out = []
    for i in range(1, n + 1):
        out.append(
            ZoneConfig(
                i,
                f"z{i}",
                weights[(i - 1) % 3],
                a=0.03 + 0.01 * ((i - 1) % 5),
                b=0.12 + 0.03 * ((i - 1) % 4),
                delta_max=6 + (i % 5),
            )
        )
    return out


def states_for(zones: list[ZoneConfig], step: int) -> dict[int, ZoneState]:
    st = {}
    for z in zones:
        # mix of fresh / stale / mid-q so Query and Act paths both run
        q = 0.15 + 0.7 * (((z.zone_id + step) % 7) / 6.0)
        delta = (z.zone_id + step) % 4
        st[z.zone_id] = ZoneState(
            q=q,
            delta=delta,
            unmet=(z.zone_id + step) % 3,
            q_at_last_obs=q,
            query_fail_streak=0,
            queried_since_obs=False,
            p_hat=0.1,
        )
    return st


def bench(n: int, reps: int, warmup: int) -> dict:
    zones = zones_n(n)
    cfg = BajisConfig()
    # warmup
    rt = GatewayRuntime()
    for w in range(warmup):
        schedule(states_for(zones, w), zones, cfg, rt)
    times_us = []
    for r in range(reps):
        rt = GatewayRuntime()
        st = states_for(zones, r)
        t0 = time.perf_counter()
        schedule(st, zones, cfg, rt)
        times_us.append((time.perf_counter() - t0) * 1e6)
    return {
        "N": n,
        "reps": reps,
        "mean_us": round(statistics.mean(times_us), 3),
        "p50_us": round(statistics.median(times_us), 3),
        "p95_us": round(sorted(times_us)[int(0.95 * (len(times_us) - 1))], 3),
        "max_us": round(max(times_us), 3),
    }


def try_plot(rows: list[dict], path: Path) -> None:
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib missing — CSV only")
        return
    xs = [r["N"] for r in rows]
    ys = [r["mean_us"] for r in rows]
    fig, ax = plt.subplots(figsize=(4.5, 3.0))
    ax.plot(xs, ys, "o-", color="#1d3557")
    ax.fill_between(
        xs,
        [r["p50_us"] for r in rows],
        [r["p95_us"] for r in rows],
        alpha=0.15,
        color="#1d3557",
    )
    ax.set_xlabel("Number of zones $N$")
    ax.set_ylabel(r"schedule() latency ($\mu$s)")
    ax.set_title("BAJIS decision cost (synthetic)")
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    print(f"wrote {path}")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--Ns", type=int, nargs="+", default=[1, 3, 6, 9, 12, 24, 48, 96])
    p.add_argument("--reps", type=int, default=400)
    p.add_argument("--warmup", type=int, default=50)
    args = p.parse_args()

    rows = [bench(n, args.reps, args.warmup) for n in args.Ns]
    OUT.mkdir(parents=True, exist_ok=True)
    csv_path = OUT / "latency_vs_n.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(
            f, fieldnames=["N", "reps", "mean_us", "p50_us", "p95_us", "max_us"]
        )
        w.writeheader()
        for r in rows:
            w.writerow(r)
            print(
                f"N={r['N']:3d}  mean={r['mean_us']:8.2f} us  "
                f"p50={r['p50_us']:8.2f}  p95={r['p95_us']:8.2f}"
            )
    print(f"wrote {csv_path}")
    try_plot(rows, OUT / "fig_latency_vs_n.png")


if __name__ == "__main__":
    main()
