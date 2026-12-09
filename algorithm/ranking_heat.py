"""Rank Act among G>0 zones: age / risk-age / entropy. Fixed harness."""
from __future__ import annotations
import csv
import math
import random
from pathlib import Path

from replay_compare import mask_lane, query_outcome
from replay_heat import load_heat, ROOT
from belief import ZoneBelief
from bajis import Action, BajisConfig, GatewayRuntime, ZoneState, schedule, evi, p_reply, inspection_gain
from cq_sweep import K_BUSY, excursion_runs

OUT = ROOT / "figures" / "dht_heat_ranking.csv"


def H2(q):
    q = min(1 - 1e-12, max(1e-12, q))
    return -q * math.log2(q) - (1 - q) * math.log2(1 - q)


def g_age(d, kappa=1.0):
    return d / (d + kappa)


def run_rank(lanes, raw, zones, p_loss, seed, excursion, mode):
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
    carry = {}
    rt = GatewayRuntime()
    cfg = BajisConfig(inspect_duration_K=K_BUSY)
    n_steps = max(len(v) for v in lanes.values())
    runs = {zid: excursion_runs(flags) for zid, flags in excursion.items()}
    credited = {zid: set() for zid in runs}
    delays = []
    n_query = n_act = 0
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
        meta = []
        for z in zones:
            st = states[z.zone_id]
            _, _, G, _ = inspection_gain(st, z, cfg)
            evi_val = evi(st.q, z.weight, p_reply(st.p_hat, cfg.query_retries))
            if mode == "age":
                score = st.delta
            elif mode == "risk_age":
                score = 0.5 * st.q + 0.5 * g_age(st.delta)
            else:
                score = (H2(st.q) + g_age(st.delta) + st.q) / 3
            meta.append((z, G, evi_val, score, st))
        rows = schedule(states, zones, cfg, rt, correlated_silence=False)
        eligible = [(z, G, evi_val, score, st) for z, G, evi_val, score, st in meta if G > 0]
        act_id = None
        if rt.inspector_free and eligible:
            eligible.sort(key=lambda t: (t[3], t[4].q, -t[0].zone_id), reverse=True)
            for z, G, evi_val, score, st in eligible:
                if st.delta >= 1 and evi_val > cfg.c_query and st.query_fail_streak < cfg.query_fail_act_threshold and not st.queried_since_obs:
                    continue
                act_id = z.zone_id
                break
        for r in rows:
            unmet[r.zone_id] = states[r.zone_id].unmet
            queried[r.zone_id] = states[r.zone_id].queried_since_obs
            action = r.action
            if act_id is not None and r.action == Action.ACT and r.zone_id != act_id:
                action = Action.WAIT
            if act_id is not None and r.zone_id == act_id and r.action != Action.QUERY:
                action = Action.ACT
            if action == Action.ACT:
                n_act += 1
                zid = act_id if act_id is not None else r.zone_id
                for j, (a, b) in enumerate(runs.get(zid, [])):
                    if a <= s <= b and j not in credited[zid]:
                        credited[zid].add(j)
                        delays.append(s - a)
                        break
                if act_id is not None:
                    rt.busy_remaining = max(1, int(cfg.inspect_duration_K))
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
    mean_d = (sum(delays) / len(delays)) if delays else float("nan")
    return n_exc, n_det, n_exc - n_det, mean_d, n_query / steps, n_act / steps


def main():
    raw, _times, excursion, _sat, zones = load_heat()
    rows_out = []
    for mode in ("age", "risk_age", "ua"):
        for p in (0.0, 0.3):
            for seed in range(3 if p == 0 else 10):
                lanes = {
                    z: mask_lane(raw[z], "bernoulli" if p > 0 else "none", p, seed + z)
                    for z in raw
                }
                n_exc, n_det, miss, delay, qr, ar = run_rank(
                    lanes, raw, zones, max(p, 0.01), seed, excursion, mode
                )
                rows_out.append(
                    {
                        "mode": mode,
                        "p": p,
                        "seed": seed,
                        "missed": miss,
                        "detected": n_det,
                        "n_exc": n_exc,
                        "mean_delay": round(delay, 2) if delay == delay else "nan",
                        "q_rate": round(qr, 3),
                        "a_rate": round(ar, 3),
                    }
                )
                print(mode, p, seed, miss, f"{n_det}/{n_exc}", f"{delay:.2f}", f"{qr:.3f}", f"{ar:.3f}")
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows_out[0].keys()))
        w.writeheader()
        w.writerows(rows_out)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
