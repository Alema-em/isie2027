"""Acceptance checks for heldout-v1 (verify only; do not tune).

Prints pass/fail for:
1) DHT_heat power-off failed_query near step 9
2) All-zone 6-min silence -> 0 BAJIS Acts; gateway_or_link_fault logged
3) +3 C slow ramp with learning on -> 0 high_risk Acts
4) 40 C step with learning on -> Act within 2 steps
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "algorithm"))

from bajis import (  # noqa: E402
    Action,
    BajisConfig,
    GatewayRuntime,
    ZoneConfig,
    ZoneState,
    schedule,
)
from belief import ZoneBelief  # noqa: E402
from replay_heat import load_heat, run_bajis  # noqa: E402


def default_zones() -> list[ZoneConfig]:
    return [
        ZoneConfig(1, "electronics", 1.5, a=0.03, b=0.12),
        ZoneConfig(2, "paper", 1.0, a=0.06, b=0.25),
        ZoneConfig(3, "supplies", 0.7, a=0.08, b=0.30),
    ]


def test_poweroff_step9() -> dict:
    raw, times, excursion, sat, zones = load_heat()
    lanes = {z: list(raw[z]) for z in raw}
    # Same call as --check-poweroff (frozen paper path: no correlated silence).
    r = run_bajis(lanes, raw, zones, 0.01, 0, excursion, sat)
    fq = [row for row in r["act_log"] if row[3] == "failed_query" and row[1] == 1]
    steps = [row[0] for row in fq]
    ok = any(abs(s - 9) <= 1 for s in steps)  # allow step 8–10 if grid edge
    return {
        "name": "poweroff_failed_query",
        "ok": ok and len(fq) >= 1,
        "failed_query_steps_z1": steps,
        "act_log_head": r["act_log"][:8],
        "n_acts": r["n_acts"],
        "n_queries": r["n_queries"],
    }


def test_all_zone_silence_6min() -> dict:
    zones = default_zones()
    beliefs = {
        z.zone_id: ZoneBelief.from_params_file(
            z.zone_id, a=z.a, b=z.b, learn_online=True, learn_baseline=True
        )
        for z in zones
    }
    fail = {z.zone_id: 0 for z in zones}
    queried = {z.zone_id: False for z in zones}
    unmet = {z.zone_id: 0 for z in zones}
    rt = GatewayRuntime()
    cfg = BajisConfig(inspect_duration_K=3)
    acts = []
    fault_logs = 0
    # 6 minutes = 6 decision steps, all zones silent
    for s in range(6):
        states = {}
        for z in zones:
            bel = beliefs[z.zone_id]
            bel.predict(1, count_link=False)
            states[z.zone_id] = ZoneState(
                q=bel.q,
                delta=bel.delta,
                unmet=unmet[z.zone_id],
                q_at_last_obs=bel.q_at_last_obs,
                query_fail_streak=fail[z.zone_id],
                queried_since_obs=queried[z.zone_id],
                p_hat=bel.p_hat,
            )
        rows = schedule(states, zones, cfg, rt, correlated_silence=True)
        for r in rows:
            unmet[r.zone_id] = states[r.zone_id].unmet
            queried[r.zone_id] = states[r.zone_id].queried_since_obs
            if r.act_reason == "gateway_or_link_fault":
                fault_logs += 1
            if r.action == Action.ACT:
                acts.append((s, r.zone_id, r.act_reason))
            elif r.action == Action.QUERY:
                # Would time out under full outage; do not increment fail when S>=2
                # (mirror live _expire correlated path).
                fail[r.zone_id] = fail[r.zone_id]  # no-op; streak frozen
                queried[r.zone_id] = False
    return {
        "name": "all_zone_silence_6min",
        "ok": len(acts) == 0 and fault_logs >= 1,
        "n_acts": len(acts),
        "acts": acts,
        "gateway_or_link_fault_logs": fault_logs,
        "note": "reason string is gateway_or_link_fault (protocol), not gateway_fault",
    }


def test_slow_ramp_plus3c() -> dict:
    """Warm room +3 C over many steps; learning on; expect no high_risk Act."""
    bel = ZoneBelief.from_params_file(1, a=0.03, b=0.12, learn_online=True, learn_baseline=True)
    assert bel.normal is not None
    mu0 = bel.normal.mu_t
    zones = [ZoneConfig(1, "electronics", 1.5, a=0.03, b=0.12)]
    # Start at fitted mean, ramp +3 C over 60 steps (0.05 C/step)
    t = mu0
    high_risk_acts = []
    rt = GatewayRuntime()
    cfg = BajisConfig(inspect_duration_K=3)
    fail = 0
    queried = False
    unmet = 0
    for s in range(60):
        t = mu0 + 3.0 * (s / 59.0)
        bel.update(t, 50.0, use_rh=False, count_link=False)
        st = ZoneState(
            q=bel.q,
            delta=bel.delta,
            unmet=unmet,
            q_at_last_obs=bel.q_at_last_obs,
            query_fail_streak=fail,
            queried_since_obs=queried,
            p_hat=bel.p_hat,
        )
        rows = schedule({1: st}, zones, cfg, rt, correlated_silence=True)
        for r in rows:
            unmet = st.unmet
            queried = st.queried_since_obs
            if r.action == Action.ACT and r.act_reason == "high_risk":
                high_risk_acts.append((s, t, bel.q, bel.normal.mu_t))
            if r.action == Action.QUERY:
                queried = False
                fail = 0
    return {
        "name": "slow_ramp_plus3C",
        "ok": len(high_risk_acts) == 0,
        "n_high_risk_acts": len(high_risk_acts),
        "mu0": round(mu0, 3),
        "mu_end": round(bel.normal.mu_t, 3) if bel.normal else None,
        "q_end": round(bel.q, 4),
        "T_end": round(t, 3),
        "first_acts": high_risk_acts[:3],
    }


def test_hot_step_40c() -> dict:
    bel = ZoneBelief.from_params_file(1, a=0.03, b=0.12, learn_online=True, learn_baseline=True)
    # Quiet burn-in so baseline is stable
    assert bel.normal is not None
    for _ in range(20):
        bel.update(bel.normal.mu_t, 50.0, use_rh=False, count_link=False)
    zones = [ZoneConfig(1, "electronics", 1.5, a=0.03, b=0.12)]
    rt = GatewayRuntime()
    cfg = BajisConfig(inspect_duration_K=3)
    fail = 0
    queried = False
    unmet = 0
    act_step = None
    act_reason = None
    for s in range(5):
        bel.update(40.0, 50.0, use_rh=False, count_link=False)
        st = ZoneState(
            q=bel.q,
            delta=bel.delta,
            unmet=unmet,
            q_at_last_obs=bel.q_at_last_obs,
            query_fail_streak=fail,
            queried_since_obs=queried,
            p_hat=bel.p_hat,
        )
        rows = schedule({1: st}, zones, cfg, rt, correlated_silence=True)
        for r in rows:
            unmet = st.unmet
            queried = st.queried_since_obs
            if r.action == Action.ACT and act_step is None:
                act_step = s
                act_reason = r.act_reason
            if r.action == Action.QUERY:
                queried = False
    ok = act_step is not None and act_step <= 1  # within 2 steps (0-indexed: 0 or 1)
    return {
        "name": "hot_step_40C",
        "ok": ok,
        "act_step": act_step,
        "act_reason": act_reason,
        "q_after_first": None,
    }


def main() -> None:
    results = [
        test_poweroff_step9(),
        test_all_zone_silence_6min(),
        test_slow_ramp_plus3c(),
        test_hot_step_40c(),
    ]
    # Fill q_after_first for hot step with a quick re-run detail
    bel = ZoneBelief.from_params_file(1, a=0.03, b=0.12, learn_online=True, learn_baseline=True)
    assert bel.normal is not None
    for _ in range(20):
        bel.update(bel.normal.mu_t, 50.0, use_rh=False, count_link=False)
    bel.update(40.0, 50.0, use_rh=False, count_link=False)
    for r in results:
        if r["name"] == "hot_step_40C":
            r["q_after_first"] = round(bel.q, 4)

    failed = []
    for r in results:
        status = "PASS" if r["ok"] else "FAIL"
        print(f"[{status}] {r['name']}: {r}")
        if not r["ok"]:
            failed.append(r["name"])
    if failed:
        print("STOP: failed:", ", ".join(failed))
        sys.exit(1)
    print("ALL ACCEPTANCE CHECKS PASSED")


if __name__ == "__main__":
    main()
