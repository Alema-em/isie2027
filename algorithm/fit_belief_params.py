"""Fit normal (f0) and excursion (f1) Gaussians; write algorithm/belief_params.json."""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Tuple

from replay_compare import ROOT, load_rx

OUT = ROOT / "algorithm" / "belief_params.json"

# DHT_disturb heat windows (from DATA.md), local event times as UTC on 2026-12-07
# Session was evening 7 Dec; timestamps in file are UTC.
DISTURB_HEAT: List[Tuple[datetime, datetime]] = [
    (
        datetime(2026, 12, 7, 22, 56, 0, tzinfo=timezone.utc),
        datetime(2026, 12, 7, 23, 1, 0, tzinfo=timezone.utc),
    ),
    (
        datetime(2026, 12, 7, 23, 3, 0, tzinfo=timezone.utc),
        datetime(2026, 12, 7, 23, 7, 0, tzinfo=timezone.utc),
    ),
    (
        datetime(2026, 12, 7, 23, 10, 0, tzinfo=timezone.utc),
        datetime(2026, 12, 7, 23, 15, 0, tzinfo=timezone.utc),
    ),
    (
        datetime(2026, 12, 7, 23, 17, 0, tzinfo=timezone.utc),
        datetime(2026, 12, 7, 23, 24, 0, tzinfo=timezone.utc),
    ),
]


def parse_utc(u: str) -> datetime:
    return datetime.fromisoformat(u.replace("Z", "+00:00"))


def mean_var(xs: List[float]) -> Tuple[float, float]:
    n = len(xs)
    if n == 0:
        return float("nan"), float("nan")
    mu = sum(xs) / n
    if n < 2:
        return mu, 4.0
    var = sum((x - mu) ** 2 for x in xs) / (n - 1)
    return mu, max(var, 0.25)


def main() -> None:
    quiet = load_rx(ROOT / "data" / "DHT_quiet" / "rx_log.csv")
    # Fit f0 on FIRST HALF only (same split as quiet eval table) — no leakage into second half.
    mid = max(1, len(quiet) // 2)
    quiet_fit = quiet[:mid]
    gap_lo = datetime(2026, 12, 8, 12, 21, 26, tzinfo=timezone.utc)
    gap_hi = datetime(2026, 12, 8, 12, 28, 7, tzinfo=timezone.utc)
    t0, h0 = [], []
    for r in quiet_fit:
        if int(float(r.get("read_ok", 1))) != 1:
            continue
        t = parse_utc(r["utc"])
        if gap_lo <= t <= gap_hi:
            continue
        T, H = float(r["T"]), float(r["RH"])
        if T > -100 and 0 < H < 99.5:
            t0.append(T)
            h0.append(H)
    mu_t0, var_t0 = mean_var(t0)
    mu_h0, var_h0 = mean_var(h0)

    disturb = load_rx(ROOT / "data" / "DHT_disturb" / "rx_log.csv")
    t1 = []
    for r in disturb:
        if int(float(r.get("read_ok", 1))) != 1:
            continue
        t = parse_utc(r["utc"])
        T = float(r["T"])
        if T < 30.0:
            continue
        if any(lo <= t <= hi for lo, hi in DISTURB_HEAT):
            t1.append(T)
    mu_t1, var_t1 = mean_var(t1)

    # placeholders a,b (paper / code defaults)
    zones = {
        "1": {"name": "electronics", "a": 0.03, "b": 0.12, "w": 1.5},
        "2": {"name": "paper", "a": 0.06, "b": 0.25, "w": 1.0},
        "3": {"name": "supplies", "a": 0.08, "b": 0.30, "w": 0.7},
    }

    params = {
        "utc_fit": datetime.now(timezone.utc).isoformat(),
        "normal": {
            "mu_t": mu_t0,
            "mu_h": mu_h0,
            "var_t": var_t0,
            "var_h": var_h0,
            "n": len(t0),
            "source": "DHT_quiet first half only (split_fit_eval); exclude 12:21:26Z–12:28:07Z if present",
            "fit_rows": mid,
            "total_rows": len(quiet),
        },
        "excursion": {
            "mu_t": mu_t1,
            "mu_h": 50.0,
            "var_t": var_t1,
            "var_h": 25.0,
            "n": len(t1),
            "source": "DHT_disturb T>=30 inside heat windows; RH unused (use_rh=False)",
            "use_rh": False,
        },
        "zones": zones,
        "a_b": "placeholders kept",
    }

    # simple sanity: Brier-like on held heat minutes vs quiet (T-only)
    def ll_norm(T: float) -> float:
        return -0.5 * ((T - mu_t0) ** 2 / var_t0 + math.log(var_t0))

    def ll_exc(T: float) -> float:
        return -0.5 * ((T - mu_t1) ** 2 / var_t1 + math.log(var_t1))

    correct = 0
    total = 0
    for T in t0[::50]:
        total += 1
        if ll_norm(T) >= ll_exc(T):
            correct += 1
    for T in t1:
        total += 1
        if ll_exc(T) > ll_norm(T):
            correct += 1
    params["sanity_Tonly_accuracy"] = round(correct / max(1, total), 4)
    params["sanity_n"] = total

    OUT.write_text(json.dumps(params, indent=2), encoding="utf-8")
    print(json.dumps(params, indent=2))
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
