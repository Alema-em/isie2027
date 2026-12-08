"""Offline comparison: duty-cycled one report/step + loss + Query that updates belief."""

from __future__ import annotations

import argparse
import csv
import random
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from bajis import (
    C_QUERY,
    Action,
    BajisConfig,
    GatewayRuntime,
    ZoneConfig,
    ZoneState,
    evi,
    schedule,
)
from belief import ZoneBelief
from query_protocol import false_fault_rate
from threshold_gateway import (
    LastValid,
    ThresholdLimits,
    periodic_poll_schedule,
    threshold_schedule,
)

ROOT = Path(__file__).resolve().parents[1]
Sample = Tuple[float, float, float, int]  # T, RH, read_ok, seq


def load_rx(path: Path) -> List[dict]:
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def limits_from_rows(rows: List[dict]) -> ThresholdLimits:
    ts, hs = [], []
    for r in rows:
        if int(float(r.get("read_ok", 1))) != 1:
            continue
        T, H = float(r["T"]), float(r["RH"])
        if T > -100 and H > -100:
            ts.append(T)
            hs.append(H)
    if not ts:
        return ThresholdLimits(24.0, 70.0)
    return ThresholdLimits(T_max=max(ts) + 1.5, RH_max=max(hs) + 3.0)


def split_fit_eval(rows: List[dict]) -> Tuple[ThresholdLimits, List[dict]]:
    """Fit limits on first half of S1; evaluate on second half."""
    mid = max(1, len(rows) // 2)
    return limits_from_rows(rows[:mid]), rows[mid:]


def subsample_per_zone(rows: List[dict], period_s: float = 60.0) -> Dict[int, List[Sample]]:
    if not rows:
        return {}
    t0 = float(rows[0]["rx_ts"])
    buckets: Dict[Tuple[int, int], dict] = {}
    for r in rows:
        z = int(r["zone_id"])
        step = int((float(r["rx_ts"]) - t0) // period_s)
        buckets[(z, step)] = r
    out: Dict[int, List[Sample]] = {}
    for (z, step), r in sorted(buckets.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        out.setdefault(z, []).append(
            (
                float(r["T"]),
                float(r["RH"]),
                int(float(r.get("read_ok", 1))),
                int(float(r.get("seq", -1))),
            )
        )
    return out


def mask_lane(
    lane: List[Sample], mode: str, p_loss: float, seed: int
) -> List[Optional[Sample]]:
    rng = random.Random(seed)
    if mode == "none":
        return list(lane)
    if mode == "gilbert":
        bad = False
        out: List[Optional[Sample]] = []
        for x in lane:
            if bad:
                if rng.random() < 0.3:
                    bad = False
            else:
                if rng.random() < 0.1:
                    bad = True
            out.append(None if bad else x)
        return out
    return [None if rng.random() < p_loss else x for x in lane]


def default_zones(ids: List[int]) -> List[ZoneConfig]:
    base = {
        1: ZoneConfig(1, "electronics", 1.5, a=0.03, b=0.12, delta_max=6),
        2: ZoneConfig(2, "paper", 1.0, a=0.06, b=0.25, delta_max=8),
        3: ZoneConfig(3, "supplies", 0.7, a=0.08, b=0.30, delta_max=10),
    }
    return [base.get(i, ZoneConfig(i, f"z{i}", 1.0)) for i in ids]


def query_succeeds(p_loss: float, retries: int, rng: random.Random) -> bool:
    for _ in range(retries + 1):
        if rng.random() >= p_loss:
            return True
    return False


def run_belief(
    lanes: Dict[int, List[Optional[Sample]]],
    raw_lanes: Dict[int, List[Sample]],
    zones: List[ZoneConfig],
    p_loss: float,
    seed: int,
    c_query: Optional[float] = None,
    query_fail_act_threshold: Optional[int] = None,
    rh_guard: bool = False,
) -> dict:
    """Successful Query feeds the true (unmasked) next reading into the belief."""
    rng = random.Random(seed + 17)
    beliefs = {z.zone_id: ZoneBelief(zone_id=z.zone_id, a=z.a, b=z.b) for z in zones}
    unmet = {z.zone_id: 0 for z in zones}
    fail_streak = {z.zone_id: 0 for z in zones}
    rh_run = {z.zone_id: 0 for z in zones}
    queried = {z.zone_id: False for z in zones}
    carry: Dict[int, Optional[Sample]] = {}
    rt = GatewayRuntime()
    cfg = BajisConfig(inspect_duration_K=3)  # query_fail_act_threshold=2 default
    if c_query is not None:
        cfg.c_query = float(c_query)
    if query_fail_act_threshold is not None:
        cfg.query_fail_act_threshold = int(query_fail_act_threshold)
    n_query = n_act = n_wait = 0
    n_low_risk_queries = n_false_fault = n_false_dispatch = 0
    n_steps = max(len(v) for v in lanes.values()) if lanes else 0

    for s in range(n_steps):
        states = {}
        for z in zones:
            lane = lanes[z.zone_id]
            rep = lane[s] if s < len(lane) else None
            # If scheduled report lost but a prior Query succeeded, use carried raw sample
            if rep is None and z.zone_id in carry and carry[z.zone_id] is not None:
                rep = carry.pop(z.zone_id)
            elif z.zone_id in carry:
                carry.pop(z.zone_id, None)

            bel = beliefs[z.zone_id]
            if rep is None or rep[2] != 1 or rep[0] <= -100:
                bel.predict(1)
            else:
                t_obs, h_obs = rep[0], rep[1]
                use_rh = True
                if rh_guard:
                    if h_obs >= 99.5:
                        rh_run[z.zone_id] += 1
                    else:
                        rh_run[z.zone_id] = 0
                    use_rh = rh_run[z.zone_id] < 2
                bel.update(t_obs, h_obs, use_rh=use_rh)
                queried[z.zone_id] = False
                fail_streak[z.zone_id] = 0
            states[z.zone_id] = ZoneState(
                q=bel.q,
                delta=bel.delta,
                unmet=unmet[z.zone_id],
                q_at_last_obs=bel.q_at_last_obs,
                query_fail_streak=fail_streak[z.zone_id],
                queried_since_obs=queried[z.zone_id],
                p_hat=max(0.01, p_loss),
            )
        rows = schedule(states, zones, cfg, rt)
        for r in rows:
            unmet[r.zone_id] = states[r.zone_id].unmet
            queried[r.zone_id] = states[r.zone_id].queried_since_obs
            if r.action == Action.ACT:
                n_act += 1
                n_false_dispatch += 1
            elif r.action == Action.QUERY:
                n_query += 1
                if query_succeeds(p_loss, cfg.query_retries, rng):
                    queried[r.zone_id] = False
                    fail_streak[r.zone_id] = 0
                    raw = raw_lanes[r.zone_id]
                    # next unmasked reading becomes the observation (VoI)
                    if s + 1 < len(raw):
                        carry[r.zone_id] = raw[s + 1]
                    if states[r.zone_id].q < 0.25:
                        n_low_risk_queries += 1
                else:
                    fail_streak[r.zone_id] += 1
                    queried[r.zone_id] = False  # another protocol allowed next step
                    n_false_fault += 1
            else:
                n_wait += 1

    steps = max(1, n_steps * len(zones))
    return {
        "policy": "belief_evi",
        "steps_zone": steps,
        "query_rate": n_query / steps,
        "act_rate": n_act / steps,
        "wait_rate": n_wait / steps,
        "queries": n_query,
        "acts": n_act,
        "low_risk_queries": n_low_risk_queries,
        "false_fault": n_false_fault,
        "false_dispatch": n_false_dispatch,
    }


def run_threshold(
    lanes: Dict[int, List[Optional[Sample]]],
    zones: List[ZoneConfig],
    limits: ThresholdLimits,
    use_query: bool,
) -> dict:
    last: Dict[int, Optional[LastValid]] = {z.zone_id: None for z in zones}
    lims = {z.zone_id: limits for z in zones}
    n_query = n_act = n_wait = n_false_dispatch = 0
    n_steps = max(len(v) for v in lanes.values()) if lanes else 0
    for s in range(n_steps):
        for z in zones:
            if last[z.zone_id] is not None:
                last[z.zone_id].age_steps += 1
            lane = lanes[z.zone_id]
            rep = lane[s] if s < len(lane) else None
            if rep is not None and rep[2] == 1 and rep[0] > -100:
                last[z.zone_id] = LastValid(rep[0], rep[1], age_steps=0)
        actions = threshold_schedule(zones, last, lims, budget=1, use_query=use_query)
        for a in actions.values():
            if a == Action.ACT:
                n_act += 1
                n_false_dispatch += 1
            elif a == Action.QUERY:
                n_query += 1
            else:
                n_wait += 1
    steps = max(1, n_steps * len(zones))
    return {
        "policy": "threshold_query" if use_query else "threshold",
        "steps_zone": steps,
        "query_rate": n_query / steps,
        "act_rate": n_act / steps,
        "wait_rate": n_wait / steps,
        "queries": n_query,
        "acts": n_act,
        "low_risk_queries": 0,
        "false_fault": 0,
        "false_dispatch": n_false_dispatch,
    }


def run_periodic(
    lanes: Dict[int, List[Optional[Sample]]],
    zones: List[ZoneConfig],
    limits: ThresholdLimits,
    m: int,
) -> dict:
    last: Dict[int, Optional[LastValid]] = {z.zone_id: None for z in zones}
    lims = {z.zone_id: limits for z in zones}
    n_query = n_act = n_wait = n_false_dispatch = 0
    n_steps = max(len(v) for v in lanes.values()) if lanes else 0
    for s in range(n_steps):
        for z in zones:
            if last[z.zone_id] is not None:
                last[z.zone_id].age_steps += 1
            lane = lanes[z.zone_id]
            rep = lane[s] if s < len(lane) else None
            if rep is not None and rep[2] == 1 and rep[0] > -100:
                last[z.zone_id] = LastValid(rep[0], rep[1], age_steps=0)
        actions = periodic_poll_schedule(zones, s, m, last, lims, budget=1)
        for a in actions.values():
            if a == Action.ACT:
                n_act += 1
                n_false_dispatch += 1
            elif a == Action.QUERY:
                n_query += 1
            else:
                n_wait += 1
    steps = max(1, n_steps * len(zones))
    return {
        "policy": f"periodic_m{m}",
        "steps_zone": steps,
        "query_rate": n_query / steps,
        "act_rate": n_act / steps,
        "wait_rate": n_wait / steps,
        "queries": n_query,
        "acts": n_act,
        "low_risk_queries": 0,
        "false_fault": 0,
        "false_dispatch": n_false_dispatch,
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--rx", type=Path, default=ROOT / "data" / "S1_baseline" / "rx_log.csv")
    p.add_argument("--p-loss", type=float, default=0.3)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--m", type=int, default=5)
    p.add_argument("--loss", choices=["bernoulli", "gilbert", "none"], default="bernoulli")
    args = p.parse_args()

    rows = load_rx(args.rx)
    limits, eval_rows = split_fit_eval(rows)
    raw_lanes = subsample_per_zone(eval_rows)
    # also need raw for carry from full eval lane alignment
    ids = sorted(raw_lanes.keys())
    zones = default_zones(ids)
    lanes = {
        z: mask_lane(raw_lanes[z], args.loss, args.p_loss, args.seed + z) for z in ids
    }

    print(
        f"rx={args.rx} raw={len(rows)} eval={len(eval_rows)} "
        f"steps/z={[len(raw_lanes[z]) for z in ids]} "
        f"limits(fit 1st half) T<{limits.T_max:.2f} RH<{limits.RH_max:.2f} "
        f"loss={args.loss} p={args.p_loss} seed={args.seed}"
    )
    print(f"false_fault_formula @0.3,r=2 -> {false_fault_rate(0.3, 2):.4f}")
    print(
        "evi:",
        "0.03", round(evi(0.03, 1.0, 0.97), 4),
        "0.30", round(evi(0.30, 1.0, 0.97), 4),
        "0.90", round(evi(0.90, 1.0, 0.97), 4),
        "C_QUERY", C_QUERY,
    )

    for r in (
        run_belief(lanes, raw_lanes, zones, args.p_loss if args.loss != "none" else 0.01, args.seed),
        run_threshold(lanes, zones, limits, use_query=False),
        run_threshold(lanes, zones, limits, use_query=True),
        run_periodic(lanes, zones, limits, args.m),
    ):
        print(
            f"{r['policy']:16s} q_rate={r['query_rate']:.4f} a_rate={r['act_rate']:.4f} "
            f"LRQ={r['low_risk_queries']} FF={r['false_fault']} FD={r['false_dispatch']} "
            f"Q={r['queries']} A={r['acts']}"
        )


if __name__ == "__main__":
    main()
