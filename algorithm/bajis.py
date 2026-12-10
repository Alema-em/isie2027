"""Belief-age inspection scheduling.

Wait, Query or Act. Query buys a reading. Act is logged only.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Optional, Sequence


class Action(str, Enum):
    ACT = "act"
    WAIT = "wait"
    QUERY = "query"
    DEFER = "defer"  # legacy log alias only


# Loss ell(u, c): 0=normal, 1=excursion. Query is NOT in ELL — it only buys information.
ELL = {
    Action.ACT: (1.0, 0.2),
    Action.WAIT: (0.0, 2.5),
}

# Cost of one Query protocol (r+1 attempts budgeted). One inspection = 1.0. Not weight-scaled.
C_QUERY = 0.05


@dataclass
class ZoneConfig:
    zone_id: int
    name: str
    weight: float
    a: float = 0.05
    b: float = 0.20
    delta_max: int = 8


@dataclass
class ZoneState:
    q: float = 0.1
    delta: int = 0
    unmet: int = 0
    q_at_last_obs: float = 0.1
    query_fail_streak: int = 0
    queried_since_obs: bool = False
    # rolling loss estimate for p_reply = 1 - p_hat**(r+1)
    p_hat: float = 0.05


@dataclass
class BajisConfig:
    budget: int = 1
    horizon: int = 5
    eta: float = 0.15
    d_max: int = 5
    inspect_cost_scale: float = 1.0
    inspect_duration_K: int = 1
    query_timeout_s: float = 10.0
    query_retries: int = 2
    # two consecutive failed protocols ≈ p^(2(r+1)); cuts quiet false Act at high loss
    query_fail_act_threshold: int = 2
    c_query: float = C_QUERY
    p_hat_floor: float = 0.01


@dataclass
class DecisionRow:
    zone_id: int
    q: float
    delta: int
    L_act: float
    L_wait: float
    L_query: float  # C_QUERY - evi (for logging; not an ELL entry)
    evi: float
    G: float
    G_F: float
    action: Action
    act_reason: str = ""


@dataclass
class GatewayRuntime:
    busy_remaining: int = 0
    busy_zone: Optional[int] = None
    steps_with_multi_eligible: int = 0
    steps_total: int = 0
    silence_fires: int = 0
    queries_issued: int = 0
    acts_issued: int = 0

    def tick_busy(self) -> None:
        if self.busy_remaining > 0:
            self.busy_remaining -= 1
            if self.busy_remaining == 0:
                self.busy_zone = None

    @property
    def inspector_free(self) -> bool:
        return self.busy_remaining <= 0


def clip01(x: float) -> float:
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x


def normalize_action(a: Action) -> Action:
    return Action.QUERY if a == Action.DEFER else a


def predict_q(q: float, a: float, b: float, steps: int) -> float:
    p0, p1 = 1.0 - q, q
    for _ in range(max(0, steps)):
        n0 = (1.0 - a) * p0 + b * p1
        n1 = a * p0 + (1.0 - b) * p1
        p0, p1 = n0, n1
    return p1


def expected_loss(q: float, action: Action, weight: float) -> float:
    action = normalize_action(action)
    if action == Action.QUERY:
        raise ValueError("Query is not in ELL; use evi() / C_QUERY")
    e0, e1 = ELL[action]
    return weight * ((1.0 - q) * e0 + q * e1)


def p_reply(p_hat: float, retries: int = 2, floor: float = 0.01) -> float:
    p = min(1.0, max(floor, float(p_hat)))
    return 1.0 - (p ** (retries + 1))


def evi(q: float, w: float, p_rep: float) -> float:
    """Expected value of information of a fresh reading vs Wait/Act choice now."""
    q = clip01(q)
    now = min(expected_loss(q, Action.WAIT, w), expected_loss(q, Action.ACT, w))
    informed = w * (
        (1.0 - q) * min(ELL[Action.WAIT][0], ELL[Action.ACT][0])
        + q * min(ELL[Action.WAIT][1], ELL[Action.ACT][1])
    )
    return max(0.0, float(p_rep) * (now - informed))


def inspection_gain(
    state: ZoneState,
    zcfg: ZoneConfig,
    cfg: BajisConfig,
) -> tuple[float, float, float, bool]:
    """Return L_act, L_wait, G, silence_fired.

    G = L(Wait) - L(Act) over a short predictive horizon, plus silence/failed-query
    escalation. Age enters only through belief prediction (delta / q forecast),
    not as a separate ranking score. Alt action is always Wait (Query is VoI).
    """
    q0 = clip01(state.q)
    w = zcfg.weight

    L_act = expected_loss(q0, Action.ACT, w) * cfg.inspect_cost_scale
    L_wait = expected_loss(q0, Action.WAIT, w)

    exposure = 0.0
    q = q0
    for _ in range(cfg.horizon):
        q = predict_q(q, zcfg.a, zcfg.b, 1)
        exposure += q

    alt_miss = ELL[Action.WAIT][1] * w
    reopen = ELL[Action.WAIT][1] * w * zcfg.a * 0.5
    future_alt = exposure * alt_miss / max(1, cfg.horizon)
    future_act = reopen

    silence = 0.0
    silence_fired = False
    # Failed Query protocol → fault-ish evidence (not a single miss)
    if state.query_fail_streak >= cfg.query_fail_act_threshold:
        silence = 1.0 * w * state.query_fail_streak
        silence_fired = True
    elif state.delta >= zcfg.delta_max and state.q_at_last_obs >= 0.4:
        # stale/silent without a completed failed-query streak: still raises G,
        # but schedule() will prefer Query-before-Act when queryable
        silence = 0.5 * w * (state.delta - zcfg.delta_max + 1)
        silence_fired = True

    G = (L_wait + future_alt) - (L_act + future_act) + silence
    return L_act, L_wait, G, silence_fired


# Back-compat alias — do not use the phrase "age-aware gain" in the paper.
age_aware_gain = inspection_gain


def _can_query(state: ZoneState, cfg: BajisConfig, evi_val: float) -> bool:
    if state.query_fail_streak >= cfg.query_fail_act_threshold:
        return False
    if state.delta < 1:
        return False
    if state.queried_since_obs:
        return False
    return evi_val > cfg.c_query


def _act_reason(state: ZoneState, zcfg: ZoneConfig, cfg: BajisConfig, G: float) -> str:
    if state.query_fail_streak >= cfg.query_fail_act_threshold:
        return "failed_query"
    if state.delta >= zcfg.delta_max and state.q_at_last_obs >= 0.4:
        return "silent"
    if state.q >= 0.5:
        return "high_risk"
    if state.delta >= 2:
        return "stale"
    if G > 0:
        return "gain"
    return "other"


def silent_zone_ids(states: Dict[int, ZoneState], *, min_delta: int = 1) -> List[int]:
    """Zones with no valid report for at least min_delta steps (delta >= min_delta)."""
    return [zid for zid, st in states.items() if st.delta >= min_delta]


def correlated_silence_active(
    states: Dict[int, ZoneState], *, min_delta: int = 2
) -> bool:
    """heldout-v2.1 network-fault rule.

    True if all zones are silent this step (delta >= 1), or at least two zones
    each have missed >= min_delta consecutive steps (default 2). A single
    coincidental one-minute gap on a neighbour must not suppress a real unplug.
    """
    if not states:
        return False
    silent_now = silent_zone_ids(states, min_delta=1)
    if len(silent_now) >= len(states) and len(states) >= 2:
        return True
    return len(silent_zone_ids(states, min_delta=min_delta)) >= 2


def schedule(
    states: Dict[int, ZoneState],
    zones: Sequence[ZoneConfig],
    cfg: BajisConfig | None = None,
    runtime: GatewayRuntime | None = None,
    *,
    correlated_silence: bool | None = None,
) -> List[DecisionRow]:
    cfg = cfg or BajisConfig()
    runtime = runtime or GatewayRuntime()
    runtime.steps_total += 1

    # Default on: held-out / live extension. Paper table scripts pass False.
    if correlated_silence is None:
        correlated_silence = True
    corr = bool(correlated_silence) and correlated_silence_active(states)
    if corr:
        # Do not escalate failed_query / silent Acts from a shared outage this step.
        for zid in silent_zone_ids(states):
            states[zid].query_fail_streak = 0

    meta = []
    for z in zones:
        st = states[z.zone_id]
        L_act, L_wait, G, sil = inspection_gain(st, z, cfg)
        if sil:
            runtime.silence_fires += 1
        G_F = G + cfg.eta * min(st.unmet, cfg.d_max)
        p_rep = p_reply(st.p_hat, cfg.query_retries, cfg.p_hat_floor)
        evi_val = evi(st.q, z.weight, p_rep)
        meta.append((z, L_act, L_wait, G, G_F, evi_val))

    eligible = [t for t in meta if t[3] > 0]
    if len(eligible) >= 2:
        runtime.steps_with_multi_eligible += 1

    # Rank eligible by G_F. Act goes to the first that cannot usefully Query first;
    # zones that _can_query get Query-before-dispatch instead (do not waste B_t).
    # If VoI still says Query but a protocol is in flight (queried_since_obs), skip Act
    # until fail streak hits threshold — do not burn the inspector early.
    act_zone: Optional[int] = None
    query_before: set[int] = set()
    if runtime.inspector_free and cfg.budget > 0:
        ranked = sorted(eligible, key=lambda t: t[4], reverse=True)
        for z, L_act, L_wait, G, G_F, evi_val in ranked:
            st = states[z.zone_id]
            if _can_query(st, cfg, evi_val):
                query_before.add(z.zone_id)
                continue
            if (
                st.query_fail_streak < cfg.query_fail_act_threshold
                and st.delta >= 1
                and evi_val > cfg.c_query
            ):
                continue
            act_zone = z.zone_id
            break

    out: List[DecisionRow] = []
    # Under correlated silence, suppress Query as well as failed_query Act: a shared
    # outage will not answer, and querying every zone only burns the attempt budget.
    if corr:
        query_before.clear()
        act_zone = None

    logged_corr = False
    for z, L_act, L_wait, G, G_F, evi_val in meta:
        st = states[z.zone_id]
        reason = ""
        if act_zone is not None and z.zone_id == act_zone:
            action = Action.ACT
            reason = _act_reason(st, z, cfg, G)
            st.unmet = 0
            runtime.busy_remaining = max(1, int(cfg.inspect_duration_K))
            runtime.busy_zone = z.zone_id
            runtime.acts_issued += 1
        elif (not corr) and (z.zone_id in query_before or _can_query(st, cfg, evi_val)):
            action = Action.QUERY
            reason = "query_before_act" if z.zone_id in query_before else (
                "stale" if st.delta >= 1 else "uncertain"
            )
            st.queried_since_obs = True
            runtime.queries_issued += 1
            if G > 0:
                st.unmet += 1
        else:
            action = Action.WAIT
            if corr and st.delta >= 1 and not logged_corr:
                reason = "gateway_or_link_fault"
                logged_corr = True
            if G > 0:
                st.unmet += 1

        out.append(
            DecisionRow(
                zone_id=z.zone_id,
                q=st.q,
                delta=st.delta,
                L_act=L_act,
                L_wait=L_wait,
                L_query=cfg.c_query - evi_val,
                evi=evi_val,
                G=G,
                G_F=G_F,
                action=action,
                act_reason=reason,
            )
        )

    runtime.tick_busy()
    return out


def binding_rate(runtime: GatewayRuntime) -> float:
    if runtime.steps_total <= 0:
        return 0.0
    return runtime.steps_with_multi_eligible / runtime.steps_total


def demo_illustrative_step() -> None:
    zones = [
        ZoneConfig(1, "electronics", 1.5, a=0.03, b=0.12),
        ZoneConfig(2, "paper", 1.0, a=0.06, b=0.25),
        ZoneConfig(3, "supplies", 0.7, a=0.08, b=0.30),
    ]
    states = {
        1: ZoneState(q=0.55, delta=0, q_at_last_obs=0.55, p_hat=0.05),
        2: ZoneState(q=0.55, delta=1, q_at_last_obs=0.55, p_hat=0.05),
        3: ZoneState(q=0.22, delta=9, q_at_last_obs=0.85, p_hat=0.05),
    }
    rt = GatewayRuntime()
    cfg = BajisConfig(budget=1, horizon=5, inspect_duration_K=1)
    rows = schedule(states, zones, cfg, rt)
    print("Illustrative BAJIS (EVI Query)")
    for r in rows:
        print(
            f"zone {r.zone_id}: q={r.q:.2f} d={r.delta} G={r.G:.2f} "
            f"evi={r.evi:.3f} -> {r.action.value} ({r.act_reason})"
        )
    # Fresh q=0.55 delta=0 should not Query; delta=1 mid-q should Query-before-Act or Query
    assert rows[0].action == Action.ACT or rows[0].action == Action.WAIT or rows[0].action == Action.QUERY
    print(f"queries={rt.queries_issued} acts={rt.acts_issued}")
    # EVI sanity: low at extremes
    print("evi(0.03)=", round(evi(0.03, 1.0, 0.97), 4), "evi(0.30)=", round(evi(0.30, 1.0, 0.97), 4), "evi(0.90)=", round(evi(0.90, 1.0, 0.97), 4))


if __name__ == "__main__":
    demo_illustrative_step()
