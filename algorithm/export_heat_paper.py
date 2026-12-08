"""Export heat detection + trade-off CSVs for Overleaf (Claude must-do #1,#3).

python algorithm/export_heat_paper.py
"""

from __future__ import annotations

import csv
import math
from collections import defaultdict
from pathlib import Path

from replay_compare import load_rx, mask_lane, default_zones
from replay_heat import (
    ROOT,
    load_heat,
    run_bajis,
    run_threshold_family,
)

FIG = ROOT / "figures"
PERIOD_S = 60.0


def agg(rows):
    out = {}
    for key in (
        "n_missed",
        "n_detected",
        "mean_delay",
        "query_rate",
        "act_rate",
        "n_acts",
        "n_queries",
        "false_dispatch",
        "sat_acts",
    ):
        vals = [r[key] for r in rows if key in r and not (isinstance(r[key], float) and math.isnan(r[key]))]
        if not vals:
            out[f"{key}_min"] = out[f"{key}_max"] = float("nan")
            out[f"{key}_mean"] = float("nan")
        else:
            out[f"{key}_min"] = min(vals)
            out[f"{key}_max"] = max(vals)
            out[f"{key}_mean"] = sum(vals) / len(vals)
    out["n_excursions"] = rows[0]["n_excursions"]
    out["n_steps"] = rows[0]["n_steps"]
    out["seeds"] = len(rows)
    hours = rows[0]["n_steps"] * PERIOD_S / 3600.0
    acts = [r["n_acts"] for r in rows]
    fds = [r["false_dispatch"] for r in rows]
    out["acts_per_hour_min"] = min(acts) / hours
    out["acts_per_hour_max"] = max(acts) / hours
    out["acts_per_hour_mean"] = (sum(acts) / len(acts)) / hours
    out["fd_min"] = min(fds)
    out["fd_max"] = max(fds)
    out["fd_mean"] = sum(fds) / len(fds)
    return out


def main() -> None:
    raw, _times, excursion, sat, zones = load_heat()

    by_pol = defaultdict(list)
    for p_loss, n_seeds in ((0.0, 3), (0.3, 10)):
        for seed in range(n_seeds):
            if p_loss == 0.0:
                lanes = {z: list(raw[z]) for z in raw}  # no mask
            else:
                lanes = {
                    z: mask_lane(raw[z], "bernoulli", p_loss, seed + z) for z in raw
                }
            for r in (
                run_bajis(lanes, raw, zones, max(p_loss, 0.01), seed, excursion, sat),
                run_threshold_family(lanes, zones, excursion, sat, name="threshold"),
                run_threshold_family(
                    lanes, zones, excursion, sat, name="threshold+wd2", watchdog=2
                ),
                run_threshold_family(
                    lanes, zones, excursion, sat, name="periodic_m4", periodic_m=4
                ),
            ):
                r["p_loss"] = p_loss
                r["seed"] = seed
                by_pol[(p_loss, r["policy"])].append(r)

    # detection table with FD + Acts
    det_path = FIG / "dht_heat_detection.csv"
    det_fields = [
        "p_loss",
        "policy",
        "n_excursions",
        "missed_min",
        "missed_max",
        "detected_min",
        "detected_max",
        "mean_delay_min",
        "mean_delay_max",
        "query_rate_min",
        "query_rate_max",
        "act_rate_min",
        "act_rate_max",
        "n_acts_min",
        "n_acts_max",
        "false_dispatch_min",
        "false_dispatch_max",
        "acts_per_hour_min",
        "acts_per_hour_max",
        "sat_acts",
        "seeds",
        "notes",
    ]
    det_rows = []
    trade_rows = []
    for (p_loss, policy), group in sorted(by_pol.items()):
        a = agg(group)
        note = "fitted T-only belief; dry heat; FD=Act outside labelled excursion step"
        det_rows.append(
            {
                "p_loss": p_loss,
                "policy": policy,
                "n_excursions": a["n_excursions"],
                "missed_min": int(a["n_missed_min"]),
                "missed_max": int(a["n_missed_max"]),
                "detected_min": int(a["n_detected_min"]),
                "detected_max": int(a["n_detected_max"]),
                "mean_delay_min": round(a["mean_delay_min"], 2),
                "mean_delay_max": round(a["mean_delay_max"], 2),
                "query_rate_min": round(a["query_rate_min"], 3),
                "query_rate_max": round(a["query_rate_max"], 3),
                "act_rate_min": round(a["act_rate_min"], 3),
                "act_rate_max": round(a["act_rate_max"], 3),
                "n_acts_min": int(a["n_acts_min"]),
                "n_acts_max": int(a["n_acts_max"]),
                "false_dispatch_min": int(a["fd_min"]),
                "false_dispatch_max": int(a["fd_max"]),
                "acts_per_hour_min": round(a["acts_per_hour_min"], 2),
                "acts_per_hour_max": round(a["acts_per_hour_max"], 2),
                "sat_acts": int(a["sat_acts_max"]),
                "seeds": a["seeds"],
                "notes": note,
            }
        )
        trade_rows.append(
            {
                "policy": policy,
                "p": p_loss,
                "acts_per_hour": round(a["acts_per_hour_mean"], 3),
                "acts_per_hour_lo": round(a["acts_per_hour_min"], 3),
                "acts_per_hour_hi": round(a["acts_per_hour_max"], 3),
                "false_dispatch_mean": round(a["fd_mean"], 3),
                "false_dispatch_lo": int(a["fd_min"]),
                "false_dispatch_hi": int(a["fd_max"]),
                "delay_mean": round(a["mean_delay_mean"], 3),
                "delay_lo": round(a["mean_delay_min"], 3),
                "delay_hi": round(a["mean_delay_max"], 3),
                "detected_mean": round(a["n_detected_mean"], 3),
                "query_rate_mean": round(a["query_rate_mean"], 3),
            }
        )

    FIG.mkdir(parents=True, exist_ok=True)
    with det_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=det_fields)
        w.writeheader()
        w.writerows(det_rows)
    trade_path = FIG / "dht_heat_tradeoff.csv"
    with trade_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(trade_rows[0].keys()))
        w.writeheader()
        w.writerows(trade_rows)
    print(f"wrote {det_path}")
    print(f"wrote {trade_path}")
    for r in det_rows:
        print(
            f"p={r['p_loss']} {r['policy']:16s} miss {r['missed_min']}-{r['missed_max']} "
            f"delay {r['mean_delay_min']}-{r['mean_delay_max']} "
            f"acts {r['n_acts_min']}-{r['n_acts_max']} "
            f"FD {r['false_dispatch_min']}-{r['false_dispatch_max']} "
            f"aph {r['acts_per_hour_min']}-{r['acts_per_hour_max']}"
        )


if __name__ == "__main__":
    main()
