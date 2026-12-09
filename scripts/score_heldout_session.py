"""Score a held-out live session folder (rx_log + decisions + events + queries).

Writes figures/<out_stem>.csv and prints a console summary. No invented numbers.
Strips NUL bytes from rx_log and reports the count.
"""

from __future__ import annotations

import argparse
import csv
import math
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "algorithm"))

from bajis import Action, ZoneConfig  # noqa: E402
from belief import ZoneBelief  # noqa: E402
from threshold_gateway import (  # noqa: E402
    LastValid,
    ThresholdLimits,
    periodic_poll_schedule,
    threshold_schedule,
)


def parse_utc(s: str) -> datetime:
    s = (s or "").strip().replace("Z", "+00:00")
    if not s:
        raise ValueError("empty utc")
    return datetime.fromisoformat(s)


def strip_nuls(path: Path) -> tuple[Path, int]:
    raw = path.read_bytes()
    n = raw.count(b"\x00")
    if n == 0:
        return path, 0
    clean = ROOT / "figures" / f"{path.stem}_nulstripped{path.suffix}"
    clean.parent.mkdir(parents=True, exist_ok=True)
    clean.write_bytes(raw.replace(b"\x00", b""))
    return clean, n


def load_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


@dataclass
class HeatEvent:
    note: str
    zone: int
    start: datetime
    end: datetime


def pair_events(rows: list[dict]) -> tuple[list[HeatEvent], list[tuple], list[tuple]]:
    heats: list[HeatEvent] = []
    unplugs: list[tuple] = []
    aps: list[tuple] = []
    open_heat: dict[str, dict] = {}
    open_unplug: dict[str, dict] = {}
    open_ap: dict | None = None
    for r in rows:
        kind = r["kind"]
        note = r.get("note") or ""
        soe = r["start_or_end"]
        t = parse_utc(r["utc_time"])
        z = int(r["zone"]) if (r.get("zone") or "").strip() else None
        if kind == "dry_heat":
            key = f"{z}:{note}"
            if soe == "start":
                open_heat[key] = {"zone": z, "note": note, "start": t}
            elif soe == "end" and key in open_heat:
                o = open_heat.pop(key)
                heats.append(HeatEvent(o["note"], o["zone"], o["start"], t))
        elif kind in ("heat_unplug", "node_unplug"):
            key = f"{kind}:{z}:{note}"
            if soe == "start":
                open_unplug[key] = {"kind": kind, "zone": z, "note": note, "start": t}
            elif soe == "end" and key in open_unplug:
                o = open_unplug.pop(key)
                unplugs.append((o["kind"], o["zone"], o["note"], o["start"], t))
        elif kind == "gateway_stop":
            if soe == "start":
                open_ap = {"start": t, "note": note}
            elif soe == "end" and open_ap:
                aps.append((open_ap["note"], open_ap["start"], t))
                open_ap = None
    return heats, unplugs, aps


def score_heats(heats, rx, decisions) -> list[dict]:
    out = []
    for h in heats:
        samples = []
        for r in rx:
            try:
                if int(r["zone_id"]) != h.zone:
                    continue
                t = parse_utc(r["utc"])
            except Exception:
                continue
            if h.start <= t <= h.end:
                try:
                    samples.append((float(r["T"]), float(r["RH"])))
                except Exception:
                    pass
        decs = []
        for r in decisions:
            try:
                if int(r["zone_id"]) != h.zone:
                    continue
                t = parse_utc(r["utc"])
            except Exception:
                continue
            if h.start <= t <= h.end:
                decs.append(r)
        tmax = max((s[0] for s in samples), default=float("nan"))
        rhmin = min((s[1] for s in samples), default=float("nan"))
        qs = [float(r["q"]) for r in decs if r.get("q") not in (None, "")]
        max_q = max(qs) if qs else float("nan")
        acted = any(r.get("action") == "act" for r in decs)
        act_reasons = "|".join(
            sorted({r.get("reason") or "" for r in decs if r.get("action") == "act"})
        )
        out.append(
            {
                "row_type": "dry_heat",
                "note": h.note,
                "zone": h.zone,
                "start_utc": h.start.isoformat(),
                "end_utc": h.end.isoformat(),
                "n_rx": len(samples),
                "Tmax": round(tmax, 3) if samples else "",
                "RHmin": round(rhmin, 3) if samples else "",
                "max_q": round(max_q, 4) if qs else "",
                "Act": int(acted),
                "act_reasons": act_reasons,
                "missed_heat_act": int(samples and tmax >= 30 and not acted),
            }
        )
    return out


def score_unplugs(unplugs, decisions) -> list[dict]:
    out = []
    for kind, zone, note, start, end in unplugs:
        act_t = None
        act_reason = ""
        for r in decisions:
            try:
                if int(r["zone_id"]) != zone or r.get("action") != "act":
                    continue
                t = parse_utc(r["utc"])
            except Exception:
                continue
            # Act after unplug start; allow a few min after end for late failed_query
            if t >= start and t <= end + timedelta(minutes=5):
                if act_t is None or t < act_t:
                    act_t = t
                    act_reason = r.get("reason") or ""
        delay_s = (act_t - start).total_seconds() if act_t else ""
        out.append(
            {
                "row_type": "unplug",
                "note": note,
                "zone": zone,
                "kind": kind,
                "start_utc": start.isoformat(),
                "end_utc": end.isoformat(),
                "act_utc": act_t.isoformat() if act_t else "",
                "act_reason": act_reason,
                "delay_s": delay_s,
                "Act": int(act_t is not None),
            }
        )
    return out


def score_ap(aps, decisions) -> list[dict]:
    out = []
    for note, start, end in aps:
        win = []
        for r in decisions:
            try:
                t = parse_utc(r["utc"])
            except Exception:
                continue
            if start <= t <= end:
                win.append(r)
        n_act = sum(1 for r in win if r.get("action") == "act")
        n_query = sum(1 for r in win if r.get("action") == "query")
        reasons = "|".join(sorted({(r.get("reason") or "") for r in win if r.get("action") == "act"}))
        out.append(
            {
                "row_type": "gateway_stop",
                "note": note,
                "start_utc": start.isoformat(),
                "end_utc": end.isoformat(),
                "n_decisions": len(win),
                "n_act": n_act,
                "n_query": n_query,
                "act_reasons": reasons,
            }
        )
    return out


def quiet_tail(events_end: datetime | None, decisions) -> dict:
    if events_end is None:
        return {"row_type": "quiet_tail", "note": "no_events_end"}
    tail = []
    for r in decisions:
        try:
            t = parse_utc(r["utc"])
        except Exception:
            continue
        if t > events_end:
            tail.append(r)
    if not tail:
        return {
            "row_type": "quiet_tail",
            "note": "empty_or_still_in_script",
            "n_decisions": 0,
            "n_act": 0,
            "hours": 0,
            "acts_per_h": "",
            "FD_acts": 0,
        }
    t0 = parse_utc(tail[0]["utc"])
    t1 = parse_utc(tail[-1]["utc"])
    hours = max(1e-9, (t1 - t0).total_seconds() / 3600.0)
    n_act = sum(1 for r in tail if r.get("action") == "act")
    # FD = any Act on quiet tail (no labelled event)
    return {
        "row_type": "quiet_tail",
        "note": "after_last_event",
        "start_utc": t0.isoformat(),
        "end_utc": t1.isoformat(),
        "n_decisions": len(tail),
        "n_act": n_act,
        "hours": round(hours, 4),
        "acts_per_h": round(n_act / hours, 4),
        "FD_acts": n_act,
    }


def reconstruct_mu_trace(rx) -> list[dict]:
    """Replay packets through ZoneBelief (v1 live settings) to recover mu_t."""
    beliefs = {
        z: ZoneBelief.from_params_file(
            z, a={1: 0.03, 2: 0.06, 3: 0.08}[z], b={1: 0.12, 2: 0.25, 3: 0.3}[z],
            learn_online=True, learn_baseline=True,
        )
        for z in (1, 2, 3)
    }
    # minute buckets: last sample per zone per minute
    by_min: dict[tuple[int, str], tuple[float, float, int]] = {}
    for r in rx:
        try:
            z = int(r["zone_id"])
            if z not in beliefs:
                continue
            t = parse_utc(r["utc"])
            T, RH = float(r["T"]), float(r["RH"])
            seq = int(float(r.get("seq") or 0))
        except Exception:
            continue
        key = (z, t.strftime("%Y-%m-%dT%H:%M"))
        by_min[key] = (T, RH, seq)

    rows = []
    # process in time order per zone
    ordered = sorted(by_min.items(), key=lambda kv: (kv[0][1], kv[0][0]))
    last_minute = {1: None, 2: None, 3: None}
    for (z, minute), (T, RH, seq) in ordered:
        bel = beliefs[z]
        # age if minute gap
        if last_minute[z] is not None:
            prev = datetime.fromisoformat(last_minute[z] + ":00+00:00")
            cur = datetime.fromisoformat(minute + ":00+00:00")
            gap = int((cur - prev).total_seconds() // 60) - 1
            if gap > 0:
                bel.predict(gap, count_link=False)
        bel.note_seq_gap(seq)
        use_rh = not (RH >= 99.5)
        bel.update(T, RH, use_rh=use_rh, count_link=False)
        rows.append(
            {
                "row_type": "mu_t_trace",
                "zone": z,
                "minute_utc": minute,
                "T": round(T, 3),
                "RH": round(RH, 3),
                "q": round(bel.q, 4),
                "mu_t": round(bel.normal.mu_t, 4) if bel.normal else "",
                "sigma_t": round(math.sqrt(bel.normal.var_t), 4) if bel.normal else "",
            }
        )
        last_minute[z] = minute
    return rows


def replay_baselines(rx, events_end: datetime | None) -> list[dict]:
    """threshold / threshold+wd2 / periodic_m4 on 60s grid from rx."""
    # Build per-zone minute last reading
    minutes: dict[str, dict[int, tuple[float, float]]] = defaultdict(dict)
    for r in rx:
        try:
            z = int(r["zone_id"])
            t = parse_utc(r["utc"])
            T, RH = float(r["T"]), float(r["RH"])
        except Exception:
            continue
        m = t.strftime("%Y-%m-%dT%H:%M")
        minutes[m][z] = (T, RH)
    if not minutes:
        return []
    grid = sorted(minutes.keys())
    zones = [
        ZoneConfig(1, "electronics", 1.5),
        ZoneConfig(2, "paper", 1.0),
        ZoneConfig(3, "supplies", 0.7),
    ]
    lims = {z.zone_id: ThresholdLimits(30.0, 70.0) for z in zones}

    def run(name: str, mode: str) -> dict:
        last: dict[int, LastValid | None] = {z.zone_id: None for z in zones}
        silent = {z.zone_id: 0 for z in zones}
        n_act = 0
        n_query = 0
        for step, m in enumerate(grid):
            for z in zones:
                if z.zone_id in minutes[m]:
                    T, RH = minutes[m][z.zone_id]
                    last[z.zone_id] = LastValid(T, RH, 0)
                    silent[z.zone_id] = 0
                elif last[z.zone_id] is not None:
                    last[z.zone_id].age_steps += 1
                    silent[z.zone_id] += 1
            if mode == "threshold":
                actions = threshold_schedule(zones, last, lims, budget=1, use_query=False)
            elif mode == "wd2":
                actions = threshold_schedule(zones, last, lims, budget=1, use_query=False)
                if not any(a == Action.ACT for a in actions.values()):
                    cands = [z for z in zones if silent[z.zone_id] >= 2]
                    cands.sort(key=lambda z: (-silent[z.zone_id], -z.weight))
                    if cands:
                        actions[cands[0].zone_id] = Action.ACT
            else:
                actions = periodic_poll_schedule(zones, step, 4, last, lims, budget=1)
            for a in actions.values():
                if a == Action.ACT:
                    n_act += 1
                elif a == Action.QUERY:
                    n_query += 1
        hours = max(1e-9, len(grid) / 60.0)
        return {
            "row_type": "baseline_replay",
            "policy": name,
            "n_minutes": len(grid),
            "n_act": n_act,
            "n_query": n_query,
            "acts_per_h": round(n_act / hours, 4),
            "queries_per_h": round(n_query / hours, 4),
        }

    return [
        run("threshold", "threshold"),
        run("threshold+wd2", "wd2"),
        run("periodic_m4", "periodic"),
    ]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--session-dir",
        type=Path,
        default=ROOT / "data" / "DHT_heldout1_pi" / "from_pi",
    )
    ap.add_argument("--out-stem", type=str, default="heldout1_v1")
    ap.add_argument("--belief-mode", choices=["v1", "v2"], default="v1")
    args = ap.parse_args()
    sess = args.session_dir
    rx_path, nul_count = strip_nuls(sess / "rx_log.csv")
    print(f"rx_log NUL bytes stripped: {nul_count} -> {rx_path}")
    rx = load_csv(rx_path)
    decisions = load_csv(sess / "decisions.csv")
    events = load_csv(sess / "events.csv")
    heats, unplugs, aps = pair_events(events)
    heat_rows = score_heats(heats, rx, decisions)
    unplug_rows = score_unplugs(unplugs, decisions)
    ap_rows = score_ap(aps, decisions)
    last_end = None
    for h in heats:
        last_end = h.end if last_end is None or h.end > last_end else last_end
    for _k, _z, _n, _s, e in unplugs:
        last_end = e if last_end is None or e > last_end else last_end
    for _n, _s, e in aps:
        last_end = e if last_end is None or e > last_end else last_end
    quiet = quiet_tail(last_end, decisions)
    mu_rows = reconstruct_mu_trace(rx)
    base_rows = replay_baselines(rx, last_end)

    out_path = ROOT / "figures" / f"{args.out_stem}.csv"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # flat rows with varying keys — write union of fields
    all_rows: list[dict] = []
    all_rows.append(
        {
            "row_type": "meta",
            "note": f"session={sess}; belief={args.belief_mode}; nul_bytes={nul_count}; n_rx={len(rx)}; n_dec={len(decisions)}",
        }
    )
    all_rows.extend(heat_rows)
    all_rows.extend(unplug_rows)
    all_rows.extend(ap_rows)
    all_rows.append(quiet)
    all_rows.extend(base_rows)
    # mu trace can be long — write separate file too
    mu_path = ROOT / "figures" / f"{args.out_stem}_mu_t_trace.csv"
    fields_mu = ["row_type", "zone", "minute_utc", "T", "RH", "q", "mu_t", "sigma_t"]
    with mu_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields_mu)
        w.writeheader()
        for r in mu_rows:
            w.writerow({k: r.get(k, "") for k in fields_mu})

    # summary csv without full mu trace
    keys: list[str] = []
    for r in all_rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with out_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        for r in all_rows:
            w.writerow(r)

    print("\n=== DRY HEAT ===")
    for r in heat_rows:
        print(
            f"  {r['note']} z{r['zone']}: Tmax={r['Tmax']} RHmin={r['RHmin']} "
            f"max_q={r['max_q']} Act={r['Act']} missed={r['missed_heat_act']}"
        )
    print("\n=== UNPLUG ===")
    for r in unplug_rows:
        print(
            f"  {r['kind']} z{r['zone']} {r['note']}: delay_s={r['delay_s']} "
            f"Act={r['Act']} reason={r['act_reason']}"
        )
    print("\n=== AP-OFF ===")
    for r in ap_rows:
        print(f"  {r['note']}: Acts={r['n_act']} Queries={r['n_query']} dec={r['n_decisions']}")
    print("\n=== QUIET TAIL ===")
    print(quiet)
    print("\n=== BASELINE REPLAY ===")
    for r in base_rows:
        print(r)
    print("\n=== MU_T (last per zone) ===")
    for z in (1, 2, 3):
        zr = [r for r in mu_rows if r["zone"] == z]
        if zr:
            print(f"  z{z}: start mu_t={zr[0]['mu_t']} end mu_t={zr[-1]['mu_t']} (n={len(zr)})")
    print(f"\nwrote {out_path}")
    print(f"wrote {mu_path}")


if __name__ == "__main__":
    main()
