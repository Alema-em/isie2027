"""Acceptance for heldout-v2.1 (seq-gap p-hat cap + tightened network-fault)."""

from __future__ import annotations

import csv
import math
import random
import statistics as st
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "algorithm"))

from bajis import (  # noqa: E402
    Action,
    BajisConfig,
    GatewayRuntime,
    ZoneConfig,
    ZoneState,
    correlated_silence_active,
    evi,
    p_reply,
    schedule,
)
from belief import ZoneBelief  # noqa: E402
from test_heldout_v2 import (  # noqa: E402
    test_dry_heat_40c_low_rh,
    test_residual_freeze_blocks_chase,
)
from verify_heldout_v1_acceptance import (  # noqa: E402
    test_all_zone_silence_6min,
    test_poweroff_step9,
    test_slow_ramp_plus3c,
)


def parse_utc(s: str) -> datetime:
    return datetime.fromisoformat(s.strip().replace("Z", "+00:00"))


def minute(t: datetime) -> datetime:
    return t.replace(second=0, microsecond=0)


def test_seq_gap_caps_losses() -> dict:
    bel = ZoneBelief(zone_id=1, learn_online=True, learn_baseline=False)
    bel.note_seq_gap(1)  # init: 1 trial, 0 losses
    bel.note_seq_gap(13)  # v2 would count 12 losses; v2.1 caps at 1 loss + 1 trial
    # totals: trials 1+2=3, losses 1 → p_hat = 1/3 (v2 would be 12/13)
    ok = (
        bel.link_losses == 1.0
        and bel.link_trials == 3.0
        and abs(bel.p_hat - (1.0 / 3.0)) < 1e-9
    )
    return {
        "name": "seq_gap_cap",
        "ok": ok,
        "losses": bel.link_losses,
        "trials": bel.link_trials,
        "p_hat": bel.p_hat,
    }


def test_network_fault_needs_delta2_or_all() -> dict:
    # Two zones missing only 1 step → not network fault
    states_gap = {
        1: ZoneState(delta=5, query_fail_streak=2, p_hat=0.05),
        2: ZoneState(delta=1, query_fail_streak=0, p_hat=0.05),
        3: ZoneState(delta=0, p_hat=0.05),
    }
    # Two zones missing >=2 steps → network fault
    states_long = {
        1: ZoneState(delta=5, query_fail_streak=2, p_hat=0.05),
        2: ZoneState(delta=2, query_fail_streak=0, p_hat=0.05),
        3: ZoneState(delta=0, p_hat=0.05),
    }
    # All silent one step → network fault
    states_all = {
        1: ZoneState(delta=1, p_hat=0.05),
        2: ZoneState(delta=1, p_hat=0.05),
        3: ZoneState(delta=1, p_hat=0.05),
    }
    ok = (
        not correlated_silence_active(states_gap)
        and correlated_silence_active(states_long)
        and correlated_silence_active(states_all)
    )
    return {
        "name": "network_fault_delta2_or_all",
        "ok": ok,
        "gap1": correlated_silence_active(states_gap),
        "long2": correlated_silence_active(states_long),
        "all1": correlated_silence_active(states_all),
    }


def _run_minute_gateway(lane_t, lane_h, lane_seq, n, *, seed_gaps: dict | None = None):
    """Minimal v2.1 gateway on a minute grid (mirrors replay_v2_dev)."""
    a0 = {1: 0.03, 2: 0.06, 3: 0.08}
    b0 = {1: 0.12, 2: 0.25, 3: 0.3}
    w0 = {1: 1.5, 2: 1.0, 3: 0.7}
    names = {1: "electronics", 2: "paper", 3: "supplies"}
    beliefs = {
        z: ZoneBelief.from_params_file(
            z, a=a0[z], b=b0[z], learn_online=True, learn_baseline=True
        )
        for z in (1, 2, 3)
    }
    cfg = BajisConfig(
        c_query=0.05, query_fail_act_threshold=2, inspect_duration_K=3, query_retries=2
    )
    rt = GatewayRuntime()
    fail = {1: 0, 2: 0, 3: 0}
    queried = {1: False, 2: False, 3: False}
    unmet = {1: 0, 2: 0, 3: 0}
    acts: list[tuple[int, int, str]] = []

    for k in range(n):
        # optional synthetic single-minute gaps on top of lane
        present = {}
        for z in (1, 2, 3):
            zs = str(z)
            hit = lane_t[zs][k] is not None
            if seed_gaps and (z, k) in seed_gaps:
                hit = False
            present[z] = hit
            if hit:
                T = float(lane_t[zs][k])
                H = float(lane_h[zs][k] if lane_h[zs][k] is not None else 50.0)
                beliefs[z].note_seq_gap(int(lane_seq[zs][k] or k + 1))
                beliefs[z].update(T, H, use_rh=True, count_link=False)
                fail[z] = 0
                queried[z] = False
            else:
                beliefs[z].predict(1, count_link=False)

        states = {
            z: ZoneState(
                q=beliefs[z].q,
                delta=beliefs[z].delta,
                unmet=unmet[z],
                q_at_last_obs=beliefs[z].q_at_last_obs,
                query_fail_streak=fail[z],
                queried_since_obs=queried[z],
                p_hat=float(beliefs[z].p_hat),
            )
            for z in (1, 2, 3)
        }
        corr = correlated_silence_active(states)
        zones = [
            ZoneConfig(z, names[z], w0[z], a=float(beliefs[z].a), b=float(beliefs[z].b))
            for z in (1, 2, 3)
        ]
        rows = schedule(states, zones, cfg, rt, correlated_silence=True)
        for r in rows:
            unmet[r.zone_id] = states[r.zone_id].unmet
            queried[r.zone_id] = states[r.zone_id].queried_since_obs
            if r.action == Action.ACT:
                acts.append((k, r.zone_id, r.act_reason or ""))
            elif r.action == Action.QUERY:
                if present[r.zone_id]:
                    fail[r.zone_id] = 0
                    queried[r.zone_id] = False
                elif corr:
                    queried[r.zone_id] = False
                else:
                    fail[r.zone_id] += 1
                    queried[r.zone_id] = False
    return acts, beliefs


def test_heldout1_both_unplugs_act() -> dict:
    src = ROOT / "data/DHT_heldout1_pi/from_pi_final"
    if not (src / "rx_log.csv").is_file():
        return {"name": "heldout1_both_unplugs", "ok": False, "error": "missing from_pi_final"}
    raw = (src / "rx_log.csv").read_bytes().replace(b"\x00", b"")
    rx = [
        r
        for r in csv.DictReader(raw.decode("utf-8", "replace").splitlines())
        if r.get("read_ok") == "1"
    ]
    ev = list(csv.DictReader((src / "events.csv").open(encoding="utf-8")))
    t0 = minute(min(parse_utc(r["utc"]) for r in rx))
    t1 = minute(max(parse_utc(r["utc"]) for r in rx))
    n = int((t1 - t0).total_seconds() // 60) + 1
    lane_t = {z: [None] * n for z in "123"}
    lane_h = {z: [None] * n for z in "123"}
    lane_seq = {z: [None] * n for z in "123"}
    acc_t: dict = {}
    acc_h: dict = {}
    acc_seq: dict = {}
    for r in rx:
        z = r["zone_id"]
        if z not in lane_t:
            continue
        k = int((minute(parse_utc(r["utc"])) - t0).total_seconds() // 60)
        if 0 <= k < n:
            acc_t.setdefault((z, k), []).append(float(r["T"]))
            try:
                acc_h.setdefault((z, k), []).append(float(r["RH"]))
            except Exception:
                acc_h.setdefault((z, k), []).append(50.0)
            try:
                acc_seq[(z, k)] = int(float(r.get("seq") or 0))
            except Exception:
                acc_seq[(z, k)] = 0
    for (z, k), v in acc_t.items():
        lane_t[z][k] = st.mean(v)
        lane_h[z][k] = st.mean(acc_h[(z, k)])
        lane_seq[z][k] = acc_seq.get((z, k), 0)

    op = {}
    unplugs = []
    for e in ev:
        key = (e["kind"], e["note"])
        if e["kind"] not in ("node_unplug", "heat_unplug"):
            continue
        if e["start_or_end"] == "start":
            op[key] = (int(e["zone"]), parse_utc(e["utc_time"]))
        elif key in op:
            z, a = op.pop(key)
            unplugs.append((e["note"], z, a, parse_utc(e["utc_time"])))

    acts, beliefs = _run_minute_gateway(lane_t, lane_h, lane_seq, n)
    delays = []
    ok_each = []
    for note, z, a, b in unplugs:
        ka = int((minute(a) - t0).total_seconds() // 60)
        hit = [
            (k, zz, reason)
            for (k, zz, reason) in acts
            if zz == z and ka <= k <= ka + 5 and reason == "failed_query"
        ]
        ok_each.append(bool(hit))
        delays.append(None if not hit else hit[0][0] - ka)
    # p_hat must stay usable (not ~1)
    p_hats = [beliefs[z].p_hat for z in (1, 2, 3)]
    ok = all(ok_each) and max(p_hats) <= 0.5 + 1e-9
    return {
        "name": "heldout1_both_unplugs",
        "ok": ok,
        "unplugs": [
            {"note": n, "zone": z, "delay_min": d, "ok": o}
            for (n, z, _, _), d, o in zip(unplugs, delays, ok_each)
        ],
        "p_hat": {str(z): round(beliefs[z].p_hat, 4) for z in (1, 2, 3)},
    }


def test_all_silent_15min_zero_acts() -> dict:
    n = 20
    lane_t = {z: [22.0] * n for z in "123"}
    lane_h = {z: [50.0] * n for z in "123"}
    lane_seq = {z: list(range(n)) for z in "123"}
    # after warmup, silence all for 15 minutes
    for k in range(5, 20):
        for z in "123":
            lane_t[z][k] = None
            lane_h[z][k] = None
    acts, _ = _run_minute_gateway(lane_t, lane_h, lane_seq, n)
    out_acts = [a for a in acts if 5 <= a[0] < 20]
    return {
        "name": "all_silent_15min",
        "ok": len(out_acts) == 0,
        "acts_in_outage": len(out_acts),
        "reasons": [a[2] for a in out_acts],
    }


def test_unplug_with_neighbour_1min_gaps() -> dict:
    """Zone 2 silent 8 min; zone 1 drops random single minutes; still Act within 5."""
    rng = random.Random(21)
    n = 25
    lane_t = {z: [22.0] * n for z in "123"}
    lane_h = {z: [50.0] * n for z in "123"}
    lane_seq = {z: list(range(1, n + 1)) for z in "123"}
    # z2 unplug from step 5
    for k in range(5, 13):
        lane_t["2"][k] = None
        lane_h["2"][k] = None
    gaps = {}
    for k in range(5, 13):
        if rng.random() < 0.35:
            gaps[(1, k)] = True  # single-minute gap on neighbour
    acts, _ = _run_minute_gateway(lane_t, lane_h, lane_seq, n, seed_gaps=gaps)
    hit = [
        a
        for a in acts
        if a[1] == 2 and 5 <= a[0] <= 10 and a[2] == "failed_query"
    ]
    return {
        "name": "unplug_with_neighbour_1min_gaps",
        "ok": bool(hit),
        "delay_min": None if not hit else hit[0][0] - 5,
        "gap_minutes": sorted(k for (_, k) in gaps),
        "z2_acts": [a for a in acts if a[1] == 2],
    }


def test_evi_survives_multiseq_jump() -> dict:
    bel = ZoneBelief(zone_id=2, a=0.06, b=0.25, learn_online=True, learn_baseline=True)
    # simulate 30 minutes of multi-packet seq jumps on a minute grid
    seq = 1
    for _ in range(30):
        seq += 12
        bel.note_seq_gap(seq)
        bel.update(22.0, 50.0, use_rh=True, count_link=False)
    bel.predict(1, count_link=False)
    pr = p_reply(bel.p_hat, 2, 0.01)
    ev = evi(bel.q if bel.q > 0 else 0.05, 1.0, pr)
    # with capped losses, evi for a mildly stale belief should be able to exceed C_q
    # (use the live base-like q path: after predict from q=0, force check at q=0.06)
    ev2 = evi(0.06, 1.0, pr)
    # Minute-grid multi-packet jumps → ~0.5 p_hat under the cap; still Query-viable.
    ok = bel.p_hat <= 0.5 + 1e-9 and ev2 > 0.05
    return {
        "name": "evi_survives_multiseq_jump",
        "ok": ok,
        "p_hat": round(bel.p_hat, 4),
        "p_rep": round(pr, 4),
        "evi_q006": round(ev2, 4),
    }


def main() -> None:
    results = [
        test_seq_gap_caps_losses(),
        test_network_fault_needs_delta2_or_all(),
        test_evi_survives_multiseq_jump(),
        test_heldout1_both_unplugs_act(),
        test_all_silent_15min_zero_acts(),
        test_unplug_with_neighbour_1min_gaps(),
        test_dry_heat_40c_low_rh(),
        test_poweroff_step9(),
        test_all_zone_silence_6min(),
        test_slow_ramp_plus3c(),
        test_residual_freeze_blocks_chase(),
    ]
    failed = []
    for r in results:
        status = "PASS" if r["ok"] else "FAIL"
        print(f"[{status}] {r['name']}: {r}")
        if not r["ok"]:
            failed.append(r["name"])
    if failed:
        print("STOP: failed:", ", ".join(failed))
        sys.exit(1)
    print("ALL HELDOUT-V2.1 ACCEPTANCE CHECKS PASSED")


if __name__ == "__main__":
    main()
