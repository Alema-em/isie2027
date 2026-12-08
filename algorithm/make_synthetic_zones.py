"""Build synthetic 3-zone traces from ONE ESP+BME280 (or DHT) recording.

Sir: use synthetic test data with one sensor set until Monday.

Modes:
1) --generate : create a fake single-zone CSV (no hardware)
2) --from-csv : expand a real single-zone rx log into 3 zones
   - zone 1: as recorded
   - zone 2: time-shifted + mild T/RH offset
   - zone 3: another shift + overlapping disturbance window copied in

Then replay through the shadow gateway belief/BAJIS loop.
"""

from __future__ import annotations

import argparse
import csv
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pi"))
sys.path.insert(0, str(ROOT / "algorithm"))

from bajis import BajisConfig  # noqa: E402
from belief import ZoneBelief  # noqa: E402
from shadow_gateway import (  # noqa: E402
    DECISION_FIELDS,
    RX_FIELDS,
    Gateway,
    default_zones,
    open_csv,
)


def generate_single_zone_csv(path: Path, steps: int = 120, seed: int = 0) -> None:
    """Pretend one ESP+BME280 sampled every decision step."""
    rng = random.Random(seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(
            f,
            fieldnames=["step", "zone_id", "seq", "ts_ms", "boot_id", "read_ok", "T", "RH"],
        )
        w.writeheader()
        for t in range(steps):
            # baseline, then a heater-like bump mid session
            if 40 <= t < 55:
                T, RH = rng.gauss(33.5, 0.8), rng.gauss(72.0, 2.0)
            else:
                T, RH = rng.gauss(26.2, 0.6), rng.gauss(49.0, 1.5)
            read_ok = 0 if rng.random() < 0.03 else 1
            if read_ok == 0:
                T, RH = -999.0, -999.0
            w.writerow(
                {
                    "step": t,
                    "zone_id": 1,
                    "seq": t,
                    "ts_ms": t * 5000,
                    "boot_id": 1,
                    "read_ok": read_ok,
                    "T": f"{T:.2f}",
                    "RH": f"{RH:.2f}",
                }
            )
    print(f"wrote single-zone source {path}")


def load_rows(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def expand_to_three_zones(rows: list[dict], seed: int = 1) -> list[dict]:
    """Map one physical trace onto zones 1,2,3 with shifts + overlap."""
    rng = random.Random(seed)
    by_step = {int(r["step"]): r for r in rows}
    steps = sorted(by_step)
    out = []
    for t in steps:
        base = by_step[t]
        # zone 1: raw
        out.append(_zone_row(base, zone_id=1, seq=t, T=float(base["T"]), RH=float(base["RH"])))

        # zone 2: look back 8 steps + cool offset (different "location")
        src2 = by_step.get(max(steps[0], t - 8), base)
        T2, RH2 = float(src2["T"]), float(src2["RH"])
        if T2 > -100:
            T2 -= 1.5
            RH2 -= 3.0
        # force overlap: during base disturbance, also disturb zone 2 a bit earlier
        if 36 <= t < 50 and T2 > -100:
            T2 = max(T2, 32.5 + rng.gauss(0, 0.4))
            RH2 = max(RH2, 70.0 + rng.gauss(0, 1.0))
        out.append(
            _zone_row(
                src2,
                zone_id=2,
                seq=t,
                T=T2,
                RH=RH2,
                read_ok=int(src2["read_ok"]),
            )
        )

        # zone 3: look back 15 steps + warm offset; dropout window (silence test)
        src3 = by_step.get(max(steps[0], t - 15), base)
        T3, RH3 = float(src3["T"]), float(src3["RH"])
        if T3 > -100:
            T3 += 0.8
            RH3 += 2.0
        if 45 <= t < 58 and T3 > -100:
            T3 = max(T3, 33.0 + rng.gauss(0, 0.5))
            RH3 = max(RH3, 71.0 + rng.gauss(0, 1.2))
        read_ok3 = int(src3["read_ok"])
        delivered = not (50 <= t < 56)  # synthetic node power-off / silence
        if not delivered:
            continue
        out.append(
            _zone_row(
                src3,
                zone_id=3,
                seq=t,
                T=T3,
                RH=RH3,
                read_ok=read_ok3,
            )
        )
    return out


def _zone_row(src: dict, zone_id: int, seq: int, T: float, RH: float, read_ok: int | None = None) -> dict:
    return {
        "step": int(src["step"]),
        "zone_id": zone_id,
        "seq": seq,
        "ts_ms": int(float(src.get("ts_ms", seq * 5000))),
        "boot_id": int(float(src.get("boot_id", 1))),
        "read_ok": int(src["read_ok"]) if read_ok is None else read_ok,
        "T": T,
        "RH": RH,
    }


def write_rx(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(
            f,
            fieldnames=["step", "zone_id", "seq", "ts_ms", "boot_id", "read_ok", "T", "RH"],
        )
        w.writeheader()
        for r in rows:
            w.writerow(
                {
                    **r,
                    "T": f"{float(r['T']):.2f}",
                    "RH": f"{float(r['RH']):.2f}",
                }
            )
    print(f"wrote synthetic 3-zone rx {path} ({len(rows)} rows)")


def replay(rows: list[dict], decision_log: Path, rx_log: Path, K: int = 3) -> None:
    zones = default_zones()
    beliefs = {i: ZoneBelief(zone_id=i, a=z.a, b=z.b) for i, z in zones.items()}
    gw = Gateway(zones=zones, beliefs=beliefs, cfg=BajisConfig(inspect_duration_K=K), shadow=True)
    fd, wd = open_csv(decision_log, DECISION_FIELDS)
    fr, wr = open_csv(rx_log, RX_FIELDS)

    by_step: dict[int, list[dict]] = {}
    for r in rows:
        by_step.setdefault(int(r["step"]), []).append(r)

    try:
        for t in sorted(by_step):
            for r in by_step[t]:
                payload = {
                    "zone_id": int(r["zone_id"]),
                    "seq": int(r["seq"]),
                    "T": float(r["T"]),
                    "RH": float(r["RH"]),
                    "ts_ms": int(r["ts_ms"]),
                    "read_ok": int(r["read_ok"]),
                    "boot_id": int(r["boot_id"]),
                }
                s = gw.on_telemetry(payload)
                wr.writerow(
                    {
                        "rx_ts": f"{s.rx_ts:.3f}",
                        "utc": "",
                        "zone_id": payload["zone_id"],
                        "seq": s.seq,
                        "ts_ms": s.ts_ms,
                        "boot_id": s.boot_id,
                        "read_ok": s.read_ok,
                        "T": s.T,
                        "RH": s.RH,
                    }
                )
            for row in gw.decision_step():
                wd.writerow(row)
            fd.flush()
            fr.flush()
    finally:
        fd.close()
        fr.close()

    bind = gw.runtime.steps_with_multi_eligible / max(1, gw.runtime.steps_total)
    print(f"replay done -> {decision_log}")
    print(f"budget-binding rate (multi-eligible steps): {bind:.3f}")
    print(f"silence_fires logged in runtime: {gw.runtime.silence_fires}")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--generate", action="store_true", help="create fake single-zone BME280-like CSV")
    p.add_argument("--from-csv", type=str, default="", help="real single-zone CSV with step,T,RH,...")
    p.add_argument("--steps", type=int, default=120)
    p.add_argument("--K", type=int, default=3)
    p.add_argument(
        "--out-dir",
        default=str(ROOT / "data" / "synthetic_from_one_sensor"),
    )
    args = p.parse_args()
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    if args.generate:
        single = out / "single_zone_source.csv"
        generate_single_zone_csv(single, steps=args.steps)
        source_rows = load_rows(single)
    elif args.from_csv:
        source_rows = load_rows(Path(args.from_csv))
    else:
        p.error("use --generate or --from-csv PATH")

    multi = expand_to_three_zones(source_rows)
    multi_path = out / "synthetic_3zone_rx.csv"
    write_rx(multi_path, multi)
    replay(
        multi,
        decision_log=out / "shadow_decisions.csv",
        rx_log=out / "rx_log_replay.csv",
        K=args.K,
    )


if __name__ == "__main__":
    main()
