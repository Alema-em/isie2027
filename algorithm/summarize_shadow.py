"""Summarize a shadow_decisions.csv for Sir update."""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from pathlib import Path


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("decision_csv")
    args = p.parse_args()
    rows = list(csv.DictReader(Path(args.decision_csv).open(encoding="utf-8")))
    if not rows:
        raise SystemExit("empty")
    steps = sorted({int(r["step"]) for r in rows})
    acts = [r for r in rows if r.get("would_act") == "1" or r.get("action") == "act"]
    by_action = Counter(r["action"] for r in rows)
    multi = max(int(r.get("multi_eligible_so_far") or 0) for r in rows)
    total = max(int(r.get("steps_total") or 0) for r in rows)
    lat = [int(r["latency_us"]) for r in rows if r.get("latency_us")]
    print(f"steps: {len(steps)}")
    print(f"decision rows: {len(rows)}")
    print(f"actions: {dict(by_action)}")
    print(f"would_act / Act count: {len(acts)}")
    print(f"budget-binding rate: {multi / max(1, total):.3f} ({multi}/{total})")
    if lat:
        print(f"latency_us: min={min(lat)} mean={sum(lat)//len(lat)} max={max(lat)}")


if __name__ == "__main__":
    main()
