"""Export DHT_heat zone-1 power-off series for fig_poweroff_template (13:00–13:15Z)."""

from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path

from belief import ZoneBelief
from replay_compare import ROOT, load_rx

LO = datetime(2026, 12, 8, 13, 0, 0, tzinfo=timezone.utc)
HI = datetime(2026, 12, 8, 13, 15, 0, tzinfo=timezone.utc)
OUT = ROOT / "figures" / "poweroff"


def parse_utc(u: str) -> datetime:
    return datetime.fromisoformat(u.replace("Z", "+00:00"))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows = load_rx(ROOT / "data" / "DHT_heat" / "rx_log.csv")
    z1 = [r for r in rows if int(r["zone_id"]) == 1 and LO <= parse_utc(r["utc"]) <= HI]

    with (OUT / "reading.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["utc", "T", "RH", "seq", "boot_id", "cause"])
        w.writeheader()
        for r in z1:
            w.writerow(
                {
                    "utc": r["utc"],
                    "T": r["T"],
                    "RH": r["RH"],
                    "seq": r["seq"],
                    "boot_id": r["boot_id"],
                    "cause": r.get("cause", ""),
                }
            )

    bel = ZoneBelief.from_params_file(1, a=0.03, b=0.12)
    # 60 s steps for belief track
    buckets = {}
    if z1:
        t0 = float(z1[0]["rx_ts"])
        for r in z1:
            step = int((float(r["rx_ts"]) - t0) // 60.0)
            buckets[step] = r
    with (OUT / "belief.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["utc", "q", "delta", "T", "RH"])
        w.writeheader()
        prev = -1
        for step in sorted(buckets):
            # predict missed minutes
            while prev >= 0 and step > prev + 1:
                bel.predict(1)
                prev += 1
                w.writerow(
                    {
                        "utc": "",
                        "q": f"{bel.q:.6f}",
                        "delta": bel.delta,
                        "T": "",
                        "RH": "",
                    }
                )
            r = buckets[step]
            bel.update(float(r["T"]), float(r["RH"]), use_rh=False)
            w.writerow(
                {
                    "utc": r["utc"],
                    "q": f"{bel.q:.6f}",
                    "delta": bel.delta,
                    "T": r["T"],
                    "RH": r["RH"],
                }
            )
            prev = step

    qpath = ROOT / "data" / "DHT_heat" / "queries.csv"
    with qpath.open(encoding="utf-8") as f:
        qrows = list(csv.DictReader(f))
    with (OUT / "queries_zone1.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(qrows[0].keys()) if qrows else [])
        if qrows:
            w.writeheader()
            for r in qrows:
                if r.get("zone") == "1":
                    w.writerow(r)

    with (OUT / "windows.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["name", "start_utc", "end_utc"])
        w.writerow(["heat_on", "2026-12-08T13:04:00+00:00", "2026-12-08T13:13:00+00:00"])
        w.writerow(["unplug", "2026-12-08T13:05:00+00:00", "2026-12-08T13:11:00+00:00"])
        w.writerow(["live_act_failed_query", "2026-12-08T13:09:06+00:00", "2026-12-08T13:09:06+00:00"])

    print(f"wrote {OUT} ({len(z1)} reading rows)")


if __name__ == "__main__":
    main()
