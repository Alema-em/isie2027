"""Build a non-overlapping held-out night schedule.

Example:
  python scripts/make_schedule.py --seed 136900456 --start 19:20 --end 22:40 --zones 1 2 3
"""

from __future__ import annotations

import argparse
import csv
import random
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Event:
    kind: str
    zone: int | None
    start: datetime
    end: datetime
    note: str = ""


def parse_today_time(hhmm: str, day: datetime) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return day.replace(hour=h, minute=m, second=0, microsecond=0)


def build_schedule(
    seed: int,
    start: datetime,
    end: datetime,
    zones: list[int],
) -> list[Event]:
    """Greedy pack: shuffle event specs, place earliest feasible slot with >=12 min gaps.

    The designated heat+unplug pair is one combined block (internal overlap allowed).
    """
    rng = random.Random(seed)

    # Specs: (kind, duration_min, zone_or_None, note, is_combo)
    specs: list[tuple] = []
    for i in range(10):
        specs.append(("dry_heat", rng.uniform(3.0, 4.0), rng.choice(zones), f"heat_{i+1}", False))

    overlap_zone = rng.choice(zones)
    other = [z for z in zones if z != overlap_zone] or zones
    specs.append(("combo_heat_unplug", 6.0, overlap_zone, "heat_for_overlap", True))
    specs.append(("node_unplug", 5.0, rng.choice(other), "unplug_no_heat", False))
    specs.append(("gateway_stop", 5.0, None, "wifi_ap_off", False))
    rng.shuffle(specs)

    gap = timedelta(minutes=12.0)
    occupied: list[tuple[datetime, datetime]] = []  # exclusive blocks for gap logic
    events: list[Event] = []

    def fits(s: datetime, e: datetime) -> bool:
        for a, b in occupied:
            # require 12 min clear between blocks
            if s < b + gap and a < e + gap:
                return False
        return True

    def earliest(duration_min: float) -> tuple[datetime, datetime] | None:
        dur = timedelta(minutes=duration_min)
        t = start
        while t + dur <= end:
            if fits(t, t + dur):
                return t, t + dur
            t += timedelta(minutes=1)
        return None

    for kind, dur, zone, note, is_combo in specs:
        slot = earliest(dur)
        if slot is None:
            raise RuntimeError(f"could not place {kind} ({note})")
        s, e = slot
        occupied.append((s, e))
        if is_combo:
            events.append(Event("dry_heat", zone, s, e, note="heat_for_overlap"))
            events.append(
                Event(
                    "heat_unplug",
                    zone,
                    e - timedelta(minutes=5.0),
                    e,
                    note="overlap_with_heat_for_overlap",
                )
            )
        else:
            events.append(Event(kind, zone, s, e, note=note))

    events.sort(key=lambda x: (x.start, x.kind))
    return events


def write_outputs(events: list[Event], out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "schedule.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(
            f,
            fieldnames=["start_local", "end_local", "duration_min", "zone", "kind", "note"],
        )
        w.writeheader()
        for e in events:
            w.writerow(
                {
                    "start_local": e.start.strftime("%Y-%m-%d %H:%M:%S"),
                    "end_local": e.end.strftime("%Y-%m-%d %H:%M:%S"),
                    "duration_min": round((e.end - e.start).total_seconds() / 60.0, 2),
                    "zone": "" if e.zone is None else e.zone,
                    "kind": e.kind,
                    "note": e.note,
                }
            )
    with (out_dir / "events.csv").open("w", newline="", encoding="utf-8") as f:
        csv.DictWriter(
            f, fieldnames=["utc_time", "zone", "kind", "start_or_end", "note"]
        ).writeheader()


def checklist(events: list[Event]) -> str:
    lines = ["# DHT_heldout1 checklist (local times)", ""]
    for e in events:
        z = "AP/all" if e.zone is None else f"zone {e.zone}"
        lines.append(
            f"- {e.start.strftime('%H:%M')}–{e.end.strftime('%H:%M')}  {e.kind:12s}  {z:8s}  {e.note}"
        )
    lines.append("")
    lines.append(
        "Rules: execute in this order only; append start/end rows to events.csv as you go."
    )
    lines.append(
        "Gateway stop = Wi-Fi AP off ~5 min with server.py still running; nodes stay up."
    )
    return "\n".join(lines)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--start", type=str, default="19:20")
    p.add_argument("--end", type=str, default="22:40")
    p.add_argument("--zones", type=int, nargs="+", default=[1, 2, 3])
    p.add_argument("--day", type=str, default=None)
    p.add_argument("--out", type=Path, default=ROOT / "data" / "DHT_heldout1")
    args = p.parse_args()
    day = (
        datetime.strptime(args.day, "%Y-%m-%d")
        if args.day
        else datetime.now().replace(second=0, microsecond=0)
    )
    start = parse_today_time(args.start, day)
    end = parse_today_time(args.end, day)
    events = build_schedule(args.seed, start, end, list(args.zones))
    write_outputs(events, args.out)
    text = checklist(events)
    (args.out / "CHECKLIST.md").write_text(text + "\n", encoding="utf-8")
    print(text)
    print(f"\nwrote {args.out / 'schedule.csv'}")
    print(f"wrote empty header {args.out / 'events.csv'}")


if __name__ == "__main__":
    main()
