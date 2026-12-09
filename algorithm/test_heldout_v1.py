"""Sanity checks for online baseline + correlated silence (pre heldout-v1 tag)."""

from __future__ import annotations

from bajis import (
    BajisConfig,
    GatewayRuntime,
    ZoneConfig,
    ZoneState,
    correlated_silence_active,
    schedule,
)
from belief import ZoneBelief, BASELINE_Q_FREEZE, BASELINE_SIGMA_T_MIN


def test_baseline_learns_when_q_low_and_freezes_when_high() -> None:
    bel = ZoneBelief(zone_id=1, q=0.05, learn_online=False, learn_baseline=True)
    assert bel.normal is not None
    bel.normal.mu_t = 22.0
    bel.normal.var_t = BASELINE_SIGMA_T_MIN**2
    mu0 = bel.normal.mu_t
    bel.update(25.0, 50.0, use_rh=True, count_link=False)
    assert bel.normal.mu_t > mu0  # drifted toward warmer room
    assert bel.normal.var_t >= BASELINE_SIGMA_T_MIN**2

    bel.q = 0.9  # will be overwritten by update; force freeze via q_before
    # High prior q: set state then call helper path by temporarily freezing
    bel.q = BASELINE_Q_FREEZE + 0.1
    mu_hot = bel.normal.mu_t
    # update predicts then Bayes — for freeze we need q_before high
    q_before = bel.q
    assert q_before >= BASELINE_Q_FREEZE
    bel._maybe_learn_baseline(40.0, 50.0, q_before=q_before, learn_rh=False)
    assert bel.normal.mu_t == mu_hot  # frozen during suspected heat


def test_baseline_step_cap() -> None:
    bel = ZoneBelief(zone_id=1, q=0.01, learn_online=False, learn_baseline=True)
    assert bel.normal is not None
    bel.normal.mu_t = 20.0
    bel.normal.var_t = BASELINE_SIGMA_T_MIN**2
    # T must stay inside the v2 residual freeze band (|T-mu| <= 3*sigma)
    # so this test still checks the Δμ cap alone.
    bel.normal.mu_t = 20.0
    bel.baseline_alpha = 1.0  # would jump fully without cap
    bel._maybe_learn_baseline(24.0, 50.0, q_before=0.01, learn_rh=False)
    assert abs(bel.normal.mu_t - 20.5) < 1e-9  # capped at +0.5


def test_correlated_silence_blocks_failed_query_act() -> None:
    zones = [
        ZoneConfig(1, "z1", 1.5),
        ZoneConfig(2, "z2", 1.0),
        ZoneConfig(3, "z3", 0.7),
    ]
    states = {
        1: ZoneState(q=0.1, delta=3, q_at_last_obs=0.1, query_fail_streak=2, p_hat=0.3),
        2: ZoneState(q=0.1, delta=3, q_at_last_obs=0.1, query_fail_streak=2, p_hat=0.3),
        3: ZoneState(q=0.1, delta=3, q_at_last_obs=0.1, query_fail_streak=2, p_hat=0.3),
    }
    assert correlated_silence_active(states)
    rows = schedule(states, zones, BajisConfig(), GatewayRuntime(), correlated_silence=True)
    assert all(r.action.value != "act" or r.act_reason != "failed_query" for r in rows)
    assert any(r.act_reason == "gateway_or_link_fault" for r in rows)

    # Single silent zone still escalates
    states1 = {
        1: ZoneState(q=0.1, delta=3, q_at_last_obs=0.1, query_fail_streak=2, p_hat=0.3),
        2: ZoneState(q=0.1, delta=0, q_at_last_obs=0.1, query_fail_streak=0, p_hat=0.05),
        3: ZoneState(q=0.1, delta=0, q_at_last_obs=0.1, query_fail_streak=0, p_hat=0.05),
    }
    rows1 = schedule(states1, zones, BajisConfig(), GatewayRuntime(), correlated_silence=True)
    acts = [r for r in rows1 if r.action.value == "act"]
    assert acts and acts[0].act_reason == "failed_query"


def test_frozen_fit_keeps_narrow_sigma() -> None:
    bel = ZoneBelief.from_params_file(1, learn_baseline=False)
    assert bel.normal is not None
    # Fitted quiet night has var_t < 1.5^2; must stay for paper tables
    assert bel.normal.var_t < BASELINE_SIGMA_T_MIN**2


if __name__ == "__main__":
    test_baseline_learns_when_q_low_and_freezes_when_high()
    test_baseline_step_cap()
    test_correlated_silence_blocks_failed_query_act()
    test_frozen_fit_keeps_narrow_sigma()
    print("ok: heldout-v1 sanity")
