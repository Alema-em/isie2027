"""Build a non-overlapping held-out night schedule.

Example:
  python scripts/make_schedule.py --seed 246279130 --start 23:15 --end 01:45 \\
      --n-heat 8 --zones 1 2 3 --out-name schedule_v2.csv
"""

from __future__ import annotations

import argparse
import csv
import random
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# Site local offset used for UTC columns in the CSV (UAE = UTC+4).
LOCAL_TZ = timezone(timedelta(hours=4))


@dataclass
class Event:
    kind: str
    zone: int | None
    start: datetime
    end: datetime
    note: str = ""


def parse_window(start_hhmm: str, end_hhmm: str, day: datetime) -> tuple[datetime, datetime]:
    sh, sm = map(int, start_hhmm.split(":"))
    eh, em = map(int, end_hhmm.split(":"))
    start = day.replace(hour=sh, minute=sm, second=0, microsecond=0)
    end = day.replace(hour=eh, minute=em, second=0, microsecond=0)
    if end <= start:
        end = end + timedelta(days=1)
    return start, end


def build_schedule(
    seed: int,
    start: datetime,
    end: datetime,
    zones: list[int],
    n_heat: int,
) -> list[Event]:
    """Greedy pack with >=12 min gaps; one designated heat+unplug overlap block."""
    rng = random.Random(seed)
    # n_heat includes the designated overlap heat (fits a 2.5 h window at ≥12 min gaps).
    if n_heat < 1:
        raise ValueError("n_heat must be >= 1")
    specs: list[tuple] = []
    # Cap heat length so 8 heats + unplug + AP-off still fit a 2.5 h window at ≥12 min gaps.
    for i in range(n_heat - 1):
        specs.append(("dry_heat", rng.uniform(3.0, 3.4), rng.choice(zones), f"heat_{i+1}", False))

    overlap_zone = rng.choice(zones)
    other = [z for z in zones if z != overlap_zone] or zones
    specs.append(("combo_heat_unplug", 6.0, overlap_zone, "heat_for_overlap", True))
    specs.append(("node_unplug", 5.0, rng.choice(other), "unplug_no_heat", False))
    specs.append(("gateway_stop", 5.0, None, "wifi_ap_off", False))
    rng.shuffle(specs)

    gap = timedelta(minutes=12.0)
    events: list[Event] = []
    # Sequential pack from window start (shuffle only chooses order of kinds).
    cursor = start
    for kind, dur, zone, note, is_combo in specs:
        length = timedelta(minutes=dur)
        if cursor + length > end:
            raise RuntimeError(
                f"could not place {kind} ({note}) in window "
                f"(need {dur:.1f} min at {cursor.strftime('%H:%M')}, end {end.strftime('%H:%M')})"
            )
        s = cursor
        e = cursor + length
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
        cursor = e + gap

    events.sort(key=lambda x: (x.start, x.kind))
    return events


def to_utc_str(local_naive: datetime) -> str:
    aware = local_naive.replace(tzinfo=LOCAL_TZ)
    return aware.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_schedule(events: list[Event], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(
            f,
            fieldnames=[
                "start_local",
                "end_local",
                "start_utc",
                "end_utc",
                "duration_min",
                "zone",
                "kind",
                "note",
            ],
        )
        w.writeheader()
        for e in events:
            w.writerow(
                {
                    "start_local": e.start.strftime("%Y-%m-%d %H:%M:%S"),
                    "end_local": e.end.strftime("%Y-%m-%d %H:%M:%S"),
                    "start_utc": to_utc_str(e.start),
                    "end_utc": to_utc_str(e.end),
                    "duration_min": round((e.end - e.start).total_seconds() / 60.0, 2),
                    "zone": "" if e.zone is None else e.zone,
                    "kind": e.kind,
                    "note": e.note,
                }
            )


def checklist(events: list[Event]) -> str:
    lines = ["# DHT_heldout1 checklist v2 (local times)", ""]
    for e in events:
        z = "AP/all" if e.zone is None else f"zone {e.zone}"
        action = {
            "dry_heat": "Heat ON until T>=30, hold, then OFF",
            "heat_unplug": "Unplug this zone (heat still on); keep others reporting",
            "node_unplug": "Unplug this zone (no heat); keep others reporting",
            "gateway_stop": "Turn Wi-Fi AP OFF; leave server.py running; nodes stay up",
        }.get(e.kind, e.kind)
        lines.append(
            f"- {e.start.strftime('%H:%M')}–{e.end.strftime('%H:%M')}  "
            f"{e.kind:12s}  {z:8s}  {e.note}"
        )
        lines.append(f"    → {action}")
        lines.append(
            f"    → append events.csv: start then end "
            f"(utc from schedule start_utc/end_utc)"
        )
    lines.append("")
    lines.append("Gateway stop = Wi-Fi AP off ~5 min; server.py stays up.")
    return "\n".join(lines)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--start", type=str, default="23:15")
    p.add_argument("--end", type=str, default="01:45")
    p.add_argument("--n-heat", type=int, default=8)
    p.add_argument("--zones", type=int, nargs="+", default=[1, 2, 3])
    p.add_argument("--day", type=str, default=None, help="YYYY-MM-DD local start day")
    p.add_argument("--out", type=Path, default=ROOT / "data" / "DHT_heldout1")
    p.add_argument("--out-name", type=str, default="schedule_v2.csv")
    args = p.parse_args()
    day = (
        datetime.strptime(args.day, "%Y-%m-%d")
        if args.day
        else datetime.now().replace(second=0, microsecond=0)
    )
    start, end = parse_window(args.start, args.end, day)
    events = build_schedule(args.seed, start, end, list(args.zones), args.n_heat)
    out_csv = args.out / args.out_name
    write_schedule(events, out_csv)
    # Keep events.csv header if missing; never wipe existing rows.
    ev = args.out / "events.csv"
    if not ev.exists():
        with ev.open("w", newline="", encoding="utf-8") as f:
            csv.DictWriter(
                f, fieldnames=["utc_time", "zone", "kind", "start_or_end", "note"]
            ).writeheader()
    text = checklist(events)
    check_path = args.out / "CHECKLIST_v2.md"
    check_path.write_text(text + "\n", encoding="utf-8")
    print(text)
    print(f"\nwrote {out_csv}")
    print(f"wrote {check_path}")


if __name__ == "__main__":
    main()
