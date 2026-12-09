"""Acceptance checks for heldout-v2 (T-only likelihood + residual baseline freeze)."""

from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "algorithm"))

from bajis import Action, BajisConfig, GatewayRuntime, ZoneConfig, ZoneState, schedule  # noqa: E402
from belief import BASELINE_SIGMA_T_MIN, ZoneBelief  # noqa: E402
from verify_heldout_v1_acceptance import (  # noqa: E402
    test_all_zone_silence_6min,
    test_poweroff_step9,
    test_slow_ramp_plus3c,
)


def test_dry_heat_40c_low_rh() -> dict:
    """40 C at 10% RH must Act within 2 steps (v2 T-only likelihood)."""
    bel = ZoneBelief.from_params_file(
        1, a=0.03, b=0.12, learn_online=True, learn_baseline=True
    )
    assert bel.normal is not None
    for _ in range(20):
        bel.update(bel.normal.mu_t, 50.0, use_rh=True, count_link=False)
    zones = [ZoneConfig(1, "electronics", 1.5, a=0.03, b=0.12)]
    rt = GatewayRuntime()
    cfg = BajisConfig(inspect_duration_K=3)
    fail = 0
    queried = False
    unmet = 0
    act_step = None
    act_reason = None
    q_first = None
    for s in range(5):
        bel.update(40.0, 10.0, use_rh=True, count_link=False)
        if s == 0:
            q_first = bel.q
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
    ok = act_step is not None and act_step <= 1
    return {
        "name": "dry_heat_40C_10pctRH",
        "ok": ok,
        "act_step": act_step,
        "act_reason": act_reason,
        "q_after_first": round(q_first, 4) if q_first is not None else None,
    }


def test_residual_freeze_blocks_chase() -> dict:
    bel = ZoneBelief(zone_id=1, q=0.05, learn_online=False, learn_baseline=True)
    assert bel.normal is not None
    bel.normal.mu_t = 22.0
    bel.normal.var_t = BASELINE_SIGMA_T_MIN**2
    mu0 = bel.normal.mu_t
    # |40-22| = 18 > 3*1.5 = 4.5 → freeze
    bel._maybe_learn_baseline(40.0, 10.0, q_before=0.05, learn_rh=False)
    return {
        "name": "residual_freeze",
        "ok": bel.normal.mu_t == mu0,
        "mu0": mu0,
        "mu_after": bel.normal.mu_t,
        "threshold": 3.0 * math.sqrt(bel.normal.var_t),
    }


def main() -> None:
    results = [
        test_poweroff_step9(),
        test_all_zone_silence_6min(),
        test_slow_ramp_plus3c(),
        test_dry_heat_40c_low_rh(),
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
    print("ALL HELDOUT-V2 ACCEPTANCE CHECKS PASSED")


if __name__ == "__main__":
    main()
