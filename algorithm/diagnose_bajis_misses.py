"""Diagnose BAJIS missed excursions on DHT_heat at p=0.3 (fixed harness)."""

from __future__ import annotations

import csv
import math
import random
from collections import Counter
from pathlib import Path
from typing import List

from bajis import Action, BajisConfig, GatewayRuntime, ZoneState, schedule, evi, p_reply, inspection_gain
from belief import ZoneBelief
from cq_sweep import K_BUSY, excursion_runs
from replay_compare import mask_lane, query_outcome
from replay_heat import ROOT, load_heat

OUT = ROOT / "figures" / "dht_heat_bajis_miss_diagnosis.csv"


def diagnose_one(lanes, raw, zones, p_loss, seed, excursion):
    rng = random.Random(seed + 17)
    beliefs = {
        z.zone_id: ZoneBelief.from_params_file(
            z.zone_id, a=z.a, b=z.b, learn_baseline=False
        )
        for z in zones
    }    unmet = {z.zone_id: 0 for z in zones}
    fail = {z.zone_id: 0 for z in zones}
    queried = {z.zone_id: False for z in zones}
    carry = {}
    rt = GatewayRuntime()
    cfg = BajisConfig(inspect_duration_K=K_BUSY)
    n_steps = max(len(v) for v in lanes.values())
    runs = {zid: excursion_runs(flags) for zid, flags in excursion.items()}
    credited = {zid: set() for zid in runs}
    run_meta = {
        zid: [{"queries": 0, "acts": 0, "end": None} for _ in run_list]
        for zid, run_list in runs.items()
    }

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
                bel.predict(1, count_link=(raw_here is not None))
            else:
                bel.update(rep[0], rep[1], use_rh=False)
                queried[z.zone_id] = False
                fail[z.zone_id] = 0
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
            zid = r.zone_id
            for j, (a, b) in enumerate(runs.get(zid, [])):
                if a <= s <= b:
                    if r.action == Action.QUERY:
                        run_meta[zid][j]["queries"] += 1
                    if r.action == Action.ACT:
                        run_meta[zid][j]["acts"] += 1
                        credited[zid].add(j)
            if r.action == Action.QUERY:
                got = query_outcome(raw[r.zone_id], s, p_loss, cfg.query_retries, rng)
                if got is not None:
                    fail[r.zone_id] = 0
                    queried[r.zone_id] = False
                    carry[r.zone_id] = got
                else:
                    fail[r.zone_id] += 1
                    queried[r.zone_id] = False
        for zid, run_list in runs.items():
            for j, (a, b) in enumerate(run_list):
                if s == b:
                    st = states[zid]
                    zcfg = next(z for z in zones if z.zone_id == zid)
                    _, _, G, _ = inspection_gain(st, zcfg, cfg)
                    run_meta[zid][j]["end"] = {
                        "q": st.q,
                        "delta": st.delta,
                        "G": G,
                        "fail": st.query_fail_streak,
                        "busy": not rt.inspector_free,
                    }

    rows = []
    for zid, run_list in runs.items():
        for j, (a, b) in enumerate(run_list):
            if j in credited[zid]:
                continue
            m = run_meta[zid][j]
            end = m["end"] or {}
            q = end.get("q", float("nan"))
            G = end.get("G", float("nan"))
            delta = end.get("delta", -1)
            fail_s = end.get("fail", -1)
            busy = end.get("busy", False)
            if m["queries"] > 0 and m["acts"] == 0 and fail_s < 2:
                cause = "query_before_act_short_window"
            elif busy and isinstance(G, float) and G > 0:
                cause = "inspector_busy_at_run_end"
            elif isinstance(G, float) and not math.isnan(G) and G <= 0:
                cause = "G_not_positive_by_run_end"
            elif fail_s >= 2 and m["acts"] == 0:
                cause = "failed_query_ready_but_no_act"
            else:
                cause = "other"
            rows.append(
                {
                    "seed": seed,
                    "p_loss": p_loss,
                    "zone_id": zid,
                    "run_idx": j,
                    "run_start": a,
                    "run_end": b,
                    "run_len": b - a + 1,
                    "queries_in_run": m["queries"],
                    "acts_in_run": m["acts"],
                    "q_end": f"{q:.4f}" if isinstance(q, float) and not math.isnan(q) else "nan",
                    "delta_end": delta,
                    "G_end": f"{G:.4f}" if isinstance(G, float) and not math.isnan(G) else "nan",
                    "fail_streak_end": fail_s,
                    "inspector_busy_end": int(busy),
                    "cause": cause,
                }
            )
    return rows


def main() -> None:
    raw, _times, excursion, _sat, zones = load_heat()
    out_rows: List[dict] = []
    for seed in range(10):
        lanes = {z: mask_lane(raw[z], "bernoulli", 0.3, seed + z) for z in raw}
        out_rows.extend(diagnose_one(lanes, raw, zones, 0.3, seed, excursion))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    if not out_rows:
        OUT.write_text("seed,cause\n", encoding="utf-8")
        print(f"wrote {OUT} (0 missed runs)")
        return
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
        w.writeheader()
        w.writerows(out_rows)
    print(f"wrote {OUT} ({len(out_rows)} missed runs)")
    print("causes:", Counter(r["cause"] for r in out_rows))


if __name__ == "__main__":
    main()
