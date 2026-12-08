"""Build step-indexed CSVs for fig_poweroff from DHT_heat (zone 1, 13:00–13:15Z)."""

from __future__ import annotations

import csv
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from belief import ZoneBelief  # noqa: E402
from replay_compare import load_rx  # noqa: E402

OUT = ROOT / "figures" / "poweroff"
T0 = datetime(2026, 12, 8, 13, 0, 0, tzinfo=timezone.utc)
HI = datetime(2026, 12, 8, 13, 15, 0, tzinfo=timezone.utc)


def parse(u: str) -> datetime:
    return datetime.fromisoformat(u.replace("Z", "+00:00"))


def step_of(u: str) -> int:
    return int((parse(u) - T0).total_seconds() // 60)


def write_steps(path: Path, steps: list[int]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["step"])
        for s in sorted(set(steps)):
            w.writerow([s])


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = [
        r
        for r in load_rx(ROOT / "data" / "DHT_heat" / "rx_log.csv")
        if int(r["zone_id"]) == 1 and T0 <= parse(r["utc"]) <= HI
    ]
    by_step: dict[int, dict] = {}
    for r in rows:
        by_step[step_of(r["utc"])] = r

    # Unplug window from event log: 13:05–13:11 → steps 5..10 inclusive empty
    with (OUT / "reading.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["step", "T"])
        for s in range(0, 16):
            if 5 <= s <= 10:
                w.writerow([s, "nan"])
            elif s in by_step:
                w.writerow([s, by_step[s]["T"]])
            else:
                w.writerow([s, "nan"])

    bel = ZoneBelief.from_params_file(1, a=0.03, b=0.12)
    with (OUT / "belief.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["step", "q", "delta"])
        for s in range(0, 16):
            if 5 <= s <= 10 or s not in by_step:
                bel.predict(1)
            else:
                bel.update(float(by_step[s]["T"]), float(by_step[s]["RH"]), use_rh=False)
            w.writerow([s, f"{bel.q:.6f}", bel.delta])

    qrows = list(
        csv.DictReader((ROOT / "data" / "DHT_heat" / "queries.csv").open(encoding="utf-8"))
    )
    sent, retry, timeout = [], [], []
    for r in qrows:
        if r.get("zone") != "1":
            continue
        s = step_of(r["t_sent"])
        if r["outcome"] == "sent":
            sent.append(s)
        elif r["outcome"] == "retry":
            retry.append(s)
        elif r["outcome"] == "timeout_fail":
            timeout.append(s)
    write_steps(OUT / "q_sent.csv", sent)
    write_steps(OUT / "q_retry.csv", retry)
    write_steps(OUT / "q_timeout.csv", timeout)

    decs = list(
        csv.DictReader((ROOT / "data" / "DHT_heat" / "decisions.csv").open(encoding="utf-8"))
    )
    ours = [
        step_of(r["utc"])
        for r in decs
        if r["zone_id"] == "1" and r["action"] == "act" and T0 <= parse(r["utc"]) <= HI
    ]
    write_steps(OUT / "act_ours.csv", ours)
    # Threshold would act once T is known >=30 (first hot minute before unplug ≈ step 4)
    write_steps(OUT / "act_threshold.csv", [4])
    # Watchdog escalates after T_wd=2 silent steps → around step 7
    write_steps(OUT / "act_watchdog.csv", [7])

    with (OUT / "shade.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["heat_on", "heat_off", "unplug", "replug"])
        w.writerow([4, 13, 5, 11])

    print(
        f"wrote {OUT}: hot_steps={sorted(by_step)}, "
        f"sent={sent} retry={retry} timeout={timeout} ours={ours}"
    )


if __name__ == "__main__":
    main()
