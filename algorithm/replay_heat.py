"""Replay DHT_heat with event-log excursion labels.

Labels (locked before seeing policy numbers):
- heat windows from data/DHT_heat/DATA.md
- excursion step = inside a heat window AND (mean T in that minute >= 30,
  OR the minute falls in the labelled power-off while heat stayed on)
- post-heat RH high with T < 30 is saturation, counted separately later

Harness fixes (CODE_REVIEW_8DEC):
- common time grid with None for silent minutes
- query fails when node has no sample that minute
- busy inspector K=3 for every policy
- p_hat estimated from injected-loss gaps (not oracle)
"""

from __future__ import annotations

import argparse
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from bajis import Action, BajisConfig, GatewayRuntime, ZoneConfig, ZoneState, schedule
from belief import ZoneBelief
from cq_sweep import excursion_runs, K_BUSY
from replay_compare import (
    ROOT,
    Sample,
    default_zones,
    load_rx,
    mask_lane,
    query_outcome,
    subsample_grid,
)
from threshold_gateway import LastValid, ThresholdLimits, periodic_poll_schedule, threshold_schedule

# Event windows from DATA.md (UTC). Inclusive wall times.
Z1_HEAT1 = (
    datetime(2026, 12, 8, 13, 4, 0, tzinfo=timezone.utc),
    datetime(2026, 12, 8, 13, 13, 0, tzinfo=timezone.utc),
)
Z1_SILENCE = (
    datetime(2026, 12, 8, 13, 5, 13, tzinfo=timezone.utc),
    datetime(2026, 12, 8, 13, 11, 51, tzinfo=timezone.utc),
)
OVERLAP = (
    datetime(2026, 12, 8, 13, 15, 0, tzinfo=timezone.utc),
    datetime(2026, 12, 8, 13, 23, 0, tzinfo=timezone.utc),
)
PAPER_LIMITS = ThresholdLimits(30.0, 70.0)


def parse_utc(u: str) -> datetime:
    return datetime.fromisoformat(u.replace("Z", "+00:00"))


def grid_datetimes(times: List[float]) -> List[datetime]:
    return [datetime.fromtimestamp(t, tz=timezone.utc) for t in times]


def in_range(t: datetime, lo: datetime, hi: datetime) -> bool:
    return lo <= t <= hi


def build_excursion(
    raw: Dict[int, List[Optional[Sample]]],
    times: List[datetime],
) -> Dict[int, List[bool]]:
    flags: Dict[int, List[bool]] = {}
    n = len(times)
    for z, lane in raw.items():
        fl = []
        for i in range(n):
            samp = lane[i] if i < len(lane) else None
            t = times[i]
            hot = bool(samp is not None and samp[0] >= 30.0)
            exc = False
            if z == 1 and in_range(t, *Z1_HEAT1) and (hot or in_range(t, *Z1_SILENCE)):
                exc = True
            if z == 1 and in_range(t, *OVERLAP) and hot:
                exc = True
            if z == 2 and in_range(t, *OVERLAP) and hot:
                exc = True
            fl.append(exc)
        flags[z] = fl
    return flags


def saturation_steps(
    raw: Dict[int, List[Optional[Sample]]],
    times: List[datetime],
    excursion: Dict[int, List[bool]],
) -> Dict[int, List[bool]]:
    """RH high and T < 30 after heat, not counted as excursion."""
    out: Dict[int, List[bool]] = {}
    n = len(times)
    for z, lane in raw.items():
        fl = []
        for i in range(n):
            samp = lane[i] if i < len(lane) else None
            t = times[i]
            after = t > Z1_HEAT1[1]
            if samp is None:
                fl.append(False)
                continue
            T, RH = samp[0], samp[1]
            sat = after and RH >= 99.5 and T < 30.0 and not excursion[z][i]
            fl.append(sat)
        out[z] = fl
    return out


def run_bajis(
    lanes: Dict[int, List[Optional[Sample]]],
    raw: Dict[int, List[Optional[Sample]]],
    zones: List[ZoneConfig],
    p_loss: float,
    seed: int,
    excursion: Dict[int, List[bool]],
    sat: Dict[int, List[bool]],
) -> dict:
    import random

    rng = random.Random(seed + 17)
    beliefs = {
        z.zone_id: ZoneBelief.from_params_file(
            z.zone_id, a=z.a, b=z.b, learn_baseline=False
        )
        for z in zones
    }
    unmet = {z.zone_id: 0 for z in zones}
    fail = {z.zone_id: 0 for z in zones}
    queried = {z.zone_id: False for z in zones}
    carry: Dict[int, Optional[Sample]] = {}
    rt = GatewayRuntime()
    cfg = BajisConfig(inspect_duration_K=K_BUSY)
    n_steps = max(len(v) for v in lanes.values())
    runs = {zid: excursion_runs(flags) for zid, flags in excursion.items()}
    credited = {zid: set() for zid in runs}
    delays: List[int] = []
    n_query = n_act = 0
    sat_acts = false_dispatch = 0
    act_log: List[Tuple[int, int, bool, str]] = []

    for s in range(n_steps):
        states = {}
        for z in zones:
            lane = lanes[z.zone_id]
            rep = lane[s] if s < len(lane) else None
            if rep is None and carry.get(z.zone_id) is not None:
                rep = carry.pop(z.zone_id)
            else:
                carry.pop(z.zone_id, None)
            bel = beliefs[z.zone_id]
            raw_here = raw[z.zone_id][s] if s < len(raw[z.zone_id]) else None
            if rep is None or rep[2] != 1 or rep[0] <= -100:
                # Physical silence ≠ Wi-Fi loss for p̂.
                bel.predict(1, count_link=(raw_here is not None))
            else:
                # Heat replay: temperature-only (paper must say so).
                bel.update(rep[0], rep[1], use_rh=False)
                queried[z.zone_id] = False
                fail[z.zone_id] = 0
            # Online a,b feed the scheduler gain; online p̂ feeds EVI.
            z.a, z.b = bel.a, bel.b
            states[z.zone_id] = ZoneState(
                q=bel.q,
                delta=bel.delta,
                unmet=unmet[z.zone_id],
                q_at_last_obs=bel.q_at_last_obs,
                query_fail_streak=fail[z.zone_id],
                queried_since_obs=queried[z.zone_id],
                p_hat=bel.p_hat,
            )
        for r in schedule(states, zones, cfg, rt, correlated_silence=False):
            unmet[r.zone_id] = states[r.zone_id].unmet
            queried[r.zone_id] = states[r.zone_id].queried_since_obs
            if r.action == Action.ACT:
                n_act += 1
                zid = r.zone_id
                in_exc = bool(s < len(excursion.get(zid, [])) and excursion[zid][s])
                act_log.append((s, zid, in_exc, r.act_reason or ""))
                if not in_exc:
                    false_dispatch += 1
                if s < len(sat.get(zid, [])) and sat[zid][s]:
                    sat_acts += 1
                for j, (a, b) in enumerate(runs.get(zid, [])):
                    if a <= s <= b and j not in credited[zid]:
                        credited[zid].add(j)
                        delays.append(s - a)
                        break
            elif r.action == Action.QUERY:
                n_query += 1
                got = query_outcome(raw[r.zone_id], s, p_loss, cfg.query_retries, rng)
                if got is not None:
                    fail[r.zone_id] = 0
                    queried[r.zone_id] = False
                    carry[r.zone_id] = got
                else:
                    fail[r.zone_id] += 1
                    queried[r.zone_id] = False

    n_exc = sum(len(v) for v in runs.values())
    n_det = sum(len(v) for v in credited.values())
    steps = max(1, n_steps * len(zones))
    return {
        "policy": "bajis",
        "n_excursions": n_exc,
        "n_detected": n_det,
        "n_missed": n_exc - n_det,
        "mean_delay": (sum(delays) / len(delays)) if delays else float("nan"),
        "delays": delays,
        "query_rate": n_query / steps,
        "act_rate": n_act / steps,
        "n_acts": n_act,
        "n_queries": n_query,
        "false_dispatch": false_dispatch,
        "sat_acts": sat_acts,
        "n_steps": n_steps,
        "credited": {z: sorted(credited[z]) for z in credited},
        "runs": {z: runs[z] for z in runs},
        "act_log": act_log,
    }


def run_threshold_family(
    lanes: Dict[int, List[Optional[Sample]]],
    zones: List[ZoneConfig],
    excursion: Dict[int, List[bool]],
    sat: Dict[int, List[bool]],
    *,
    watchdog: Optional[int] = None,
    periodic_m: Optional[int] = None,
    name: str,
    busy_K: int = K_BUSY,
) -> dict:
    n_steps = max(len(v) for v in lanes.values())
    last: Dict[int, Optional[LastValid]] = {z.zone_id: None for z in zones}
    lims = {z.zone_id: PAPER_LIMITS for z in zones}
    runs = {zid: excursion_runs(flags) for zid, flags in excursion.items()}
    credited = {zid: set() for zid in runs}
    delays: List[int] = []
    n_query = n_act = sat_acts = false_dispatch = 0
    silent = {z.zone_id: 0 for z in zones}
    rt = GatewayRuntime()

    for s in range(n_steps):
        for z in zones:
            lane = lanes[z.zone_id]
            rep = lane[s] if s < len(lane) else None
            if rep is None or rep[2] != 1:
                silent[z.zone_id] += 1
                if last[z.zone_id] is not None:
                    last[z.zone_id].age_steps += 1
            else:
                silent[z.zone_id] = 0
                last[z.zone_id] = LastValid(rep[0], rep[1], age_steps=0)

        if periodic_m is not None:
            actions = periodic_poll_schedule(zones, s, periodic_m, last, lims, budget=1)
        else:
            actions = threshold_schedule(zones, last, lims, budget=1, use_query=False)
            if watchdog is not None:
                acted = any(a == Action.ACT for a in actions.values())
                if not acted:
                    cands = [z for z in zones if silent[z.zone_id] >= watchdog]
                    cands.sort(key=lambda z: (-silent[z.zone_id], -z.weight))
                    if cands:
                        actions[cands[0].zone_id] = Action.ACT

        # Same busy inspector as BAJIS
        for zid, a in list(actions.items()):
            if a == Action.ACT and not rt.inspector_free:
                actions[zid] = Action.WAIT

        acted = False
        for zid, a in actions.items():
            if a == Action.ACT and not acted:
                n_act += 1
                acted = True
                rt.busy_remaining = max(1, int(busy_K))
                rt.busy_zone = zid
                in_exc = bool(s < len(excursion.get(zid, [])) and excursion[zid][s])
                if not in_exc:
                    false_dispatch += 1
                if s < len(sat.get(zid, [])) and sat[zid][s]:
                    sat_acts += 1
                for j, (lo, hi) in enumerate(runs.get(zid, [])):
                    if lo <= s <= hi and j not in credited[zid]:
                        credited[zid].add(j)
                        delays.append(s - lo)
                        break
            elif a == Action.QUERY:
                n_query += 1
        rt.tick_busy()

    n_exc = sum(len(v) for v in runs.values())
    n_det = sum(len(v) for v in credited.values())
    steps = max(1, n_steps * len(zones))
    return {
        "policy": name,
        "n_excursions": n_exc,
        "n_detected": n_det,
        "n_missed": n_exc - n_det,
        "mean_delay": (sum(delays) / len(delays)) if delays else float("nan"),
        "delays": delays,
        "query_rate": n_query / steps,
        "act_rate": n_act / steps,
        "n_acts": n_act,
        "n_queries": n_query,
        "false_dispatch": false_dispatch,
        "sat_acts": sat_acts,
        "n_steps": n_steps,
        "credited": {z: sorted(credited[z]) for z in credited},
        "runs": runs,
    }


def load_heat():
    rows = load_rx(ROOT / "data" / "DHT_heat" / "rx_log.csv")
    raw, times_f = subsample_grid(rows)
    times = grid_datetimes(times_f)
    excursion = build_excursion(raw, times)
    sat = saturation_steps(raw, times, excursion)
    zones = default_zones(sorted(raw))
    return raw, times, excursion, sat, zones


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--p-loss", type=float, default=0.0)
    p.add_argument("--seeds", type=int, nargs="+", default=[0])
    p.add_argument("--check-poweroff", action="store_true")
    args = p.parse_args()

    raw, times, excursion, sat, zones = load_heat()
    print(f"grid_steps={len(times)}  lanes z1/z2/z3 = "
          f"{sum(1 for x in raw[1] if x is None)}/"
          f"{sum(1 for x in raw[2] if x is None)}/"
          f"{sum(1 for x in raw[3] if x is None)}")
    for z in sorted(raw):
        runs = excursion_runs(excursion[z])
        print(f"  z{z}: excursion_runs={runs} hot={sum(1 for x in raw[z] if x and x[0] >= 30)}")

    if args.check_poweroff:
        # p=0 should show queries then failed_query Act during z1 silence
        lanes = {z: list(raw[z]) for z in raw}
        r = run_bajis(lanes, raw, zones, 0.01, 0, excursion, sat)
        print("BAJIS p=0 act_log (step,zone,in_exc,reason):")
        for row in r["act_log"]:
            print(" ", row)
        print("queries", r["n_queries"], "acts", r["n_acts"], "FD", r["false_dispatch"])
        return

    for seed in args.seeds:
        if args.p_loss <= 0:
            lanes = {z: list(raw[z]) for z in raw}
        else:
            lanes = {z: mask_lane(raw[z], "bernoulli", args.p_loss, seed + z) for z in raw}
        for r in (
            run_bajis(lanes, raw, zones, max(args.p_loss, 0.01), seed, excursion, sat),
            run_threshold_family(lanes, zones, excursion, sat, name="threshold"),
            run_threshold_family(lanes, zones, excursion, sat, name="threshold+wd2", watchdog=2),
            run_threshold_family(lanes, zones, excursion, sat, name="periodic_m4", periodic_m=4),
        ):
            print(
                f"seed={seed} {r['policy']:16s} miss={r['n_missed']}/{r['n_excursions']} "
                f"delay={r['mean_delay']:.2f} acts={r['n_acts']} FD={r['false_dispatch']} "
                f"q={r['query_rate']:.3f}"
            )


if __name__ == "__main__":
    main()
