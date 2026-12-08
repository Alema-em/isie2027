"""Multi-zone sanity harness. Not paper evidence.

- Act holds zone at c=0 until the trace excursion ends; readings follow post-reset state
- episode counts come from the trace, not the chopped reset copy
- every policy uses the same non-selected rule (Query if L_query < L_wait)
- shared eligibility via G>0 (same as BAJIS), not a mismatched q threshold
- silence uses q_at_last_obs
- disagreement only if top-two q gap >= 0.05; also track whether BAJIS pick had c=1
- predict-then-update lives in belief.update
"""

from __future__ import annotations

import csv
import math
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from bajis import (
    ELL,
    Action,
    BajisConfig,
    GatewayRuntime,
    ZoneConfig,
    ZoneState,
    age_aware_gain,
    schedule,
)
from belief import ZoneBelief


@dataclass
class TraceStep:
    latent: Dict[int, int]
    delivered: Dict[int, bool]
    # raw generator reading for the *trace* latent (used only if not held clear)
    reading_if_latent: Dict[int, Tuple[float, float]]


@dataclass
class EpisodeStats:
    opened: int = 0
    served: int = 0
    time_to_act: List[float] = field(default_factory=list)


@dataclass
class RunResult:
    policy: str
    regret_per_step: float
    acts_per_step: float
    episodes_opened: int
    episodes_served: float
    mean_tti: float
    disagree_gap: float
    disagree_correct: float


def make_zones(hetero: bool) -> List[ZoneConfig]:
    if hetero:
        return [
            ZoneConfig(1, "electronics", 1.5, a=0.03, b=0.12, delta_max=6),
            ZoneConfig(2, "paper", 1.0, a=0.06, b=0.25, delta_max=8),
            ZoneConfig(3, "supplies", 0.7, a=0.08, b=0.30, delta_max=10),
        ]
    return [
        ZoneConfig(1, "electronics", 1.0, a=0.05, b=0.20),
        ZoneConfig(2, "paper", 1.0, a=0.05, b=0.20),
        ZoneConfig(3, "supplies", 1.0, a=0.05, b=0.20),
    ]


def gen_reading(c: int, rng: random.Random, mismatch: bool) -> Tuple[float, float]:
    if c == 0:
        t = rng.gauss(26.5 if mismatch else 26.0, 2.5 if mismatch else 1.2)
        h = rng.gauss(52.0 if mismatch else 50.0, 6.0 if mismatch else 3.0)
    else:
        t = rng.gauss(34.0 if mismatch else 33.5, 2.8 if mismatch else 1.5)
        h = rng.gauss(75.0 if mismatch else 73.0, 7.0 if mismatch else 4.0)
    return t, h


def build_trace(
    zones: List[ZoneConfig],
    steps: int,
    loss_p: float,
    seed: int,
    mismatch: bool,
) -> List[TraceStep]:
    rng_lat = random.Random(seed + 11)
    rng_noise = random.Random(seed + 22)
    rng_loss = random.Random(seed + 33)

    latent = {z.zone_id: 0 for z in zones}
    out: List[TraceStep] = []
    for t in range(steps):
        for z in zones:
            c = latent[z.zone_id]
            in_burst = 40 <= t < 70 and z.zone_id in (2, 3)
            if c == 0:
                if rng_lat.random() < z.a or in_burst:
                    latent[z.zone_id] = 1
            else:
                if (not in_burst) and rng_lat.random() < z.b:
                    latent[z.zone_id] = 0

        delivered = {}
        reading = {}
        snap = dict(latent)
        for z in zones:
            delivered[z.zone_id] = rng_loss.random() >= loss_p
            reading[z.zone_id] = gen_reading(snap[z.zone_id], rng_noise, mismatch)
        out.append(TraceStep(latent=snap, delivered=delivered, reading_if_latent=reading))
    return out


def count_trace_episodes(trace: List[TraceStep], zone_ids: List[int]) -> int:
    opened = 0
    prev = {i: 0 for i in zone_ids}
    for step in trace:
        for i in zone_ids:
            c = step.latent[i]
            if c == 1 and prev[i] == 0:
                opened += 1
            prev[i] = c
    return opened


def instantaneous_regret(action: Action, c: int, weight: float) -> float:
    best = Action.ACT if c == 1 else Action.WAIT
    return weight * (ELL[action][c] - ELL[best][c])


def gains_for_states(
    zones: List[ZoneConfig],
    beliefs: Dict[int, ZoneBelief],
    unmet: Dict[int, int],
    cfg: BajisConfig,
) -> Dict[int, Tuple[float, float, float, float]]:
    """zid -> (L_act, L_wait, G, G_F)"""
    out = {}
    for z in zones:
        st = ZoneState(
            q=beliefs[z.zone_id].q,
            delta=beliefs[z.zone_id].delta,
            unmet=unmet[z.zone_id],
            q_at_last_obs=beliefs[z.zone_id].q_at_last_obs,
        )
        L_act, L_wait, G, _sil = age_aware_gain(st, z, cfg)
        G_F = G + cfg.eta * min(st.unmet, cfg.d_max)
        out[z.zone_id] = (L_act, L_wait, G, G_F)
    return out

def pick_actions(
    policy: str,
    zones: List[ZoneConfig],
    beliefs: Dict[int, ZoneBelief],
    unmet: Dict[int, int],
    rr_idx: int,
    effective_c: Dict[int, int],
    cfg: BajisConfig,
    runtime: GatewayRuntime,
) -> Tuple[Dict[int, Action], int, Optional[int], Optional[int], float]:
    """Returns actions, rr_idx, bajis_choice, maxq_choice, top_gap."""
    gmap = gains_for_states(zones, beliefs, unmet, cfg)
    eligible = [z for z in zones if gmap[z.zone_id][2] > 0]

    qs = sorted(((beliefs[z.zone_id].q, z.zone_id) for z in zones), reverse=True)
    top_gap = qs[0][0] - qs[1][0] if len(qs) >= 2 else 0.0
    maxq_choice = max(eligible, key=lambda z: beliefs[z.zone_id].q).zone_id if eligible else None

    actions: Dict[int, Action] = {}
    bajis_choice = None

    if policy == "bajis":
        states = {
            z.zone_id: ZoneState(
                q=beliefs[z.zone_id].q,
                delta=beliefs[z.zone_id].delta,
                unmet=unmet[z.zone_id],
                q_at_last_obs=beliefs[z.zone_id].q_at_last_obs,
            )
            for z in zones
        }
        rows = schedule(states, zones, cfg, runtime)
        for r in rows:
            actions[r.zone_id] = r.action
            unmet[r.zone_id] = states[r.zone_id].unmet
            if r.action == Action.ACT:
                bajis_choice = r.zone_id
        return actions, rr_idx, bajis_choice, maxq_choice, top_gap

    # baselines share inspector busy lock
    chosen = None
    if runtime.inspector_free:
        if policy == "max_q":
            chosen = maxq_choice
        elif policy == "age_first":
            if eligible:
                chosen = max(eligible, key=lambda z: beliefs[z.zone_id].delta).zone_id
        elif policy == "round_robin":
            if eligible:
                ordered = sorted(eligible, key=lambda z: z.zone_id)
                chosen = ordered[rr_idx % len(ordered)].zone_id
                rr_idx += 1
        elif policy == "oracle":
            needy = [z for z in zones if effective_c[z.zone_id] == 1]
            if needy:
                chosen = max(needy, key=lambda z: z.weight).zone_id
        else:
            raise ValueError(policy)

    runtime.steps_total += 1
    if len(eligible) >= 2:
        runtime.steps_with_multi_eligible += 1

    for z in zones:
        _La, Lw, G, _Gf = gmap[z.zone_id]
        if chosen is not None and z.zone_id == chosen:
            actions[z.zone_id] = Action.ACT
            unmet[z.zone_id] = 0
            runtime.busy_remaining = max(1, int(cfg.inspect_duration_K))
            runtime.busy_zone = z.zone_id
        else:
            # Baselines Wait when not selected; EVI Query lives in schedule()/bajis
            actions[z.zone_id] = Action.WAIT
            if G > 0 and policy != "oracle":
                unmet[z.zone_id] += 1
    runtime.tick_busy()
    return actions, rr_idx, None, maxq_choice, top_gap


def run_on_trace(
    policy: str,
    zones: List[ZoneConfig],
    trace: List[TraceStep],
    mismatch_noise_rng_seed: int,
) -> RunResult:
    cfg = BajisConfig(budget=1, horizon=5)
    beliefs = {
        z.zone_id: ZoneBelief(zone_id=z.zone_id, a=z.a, b=z.b, q=0.1) for z in zones
    }
    unmet = {z.zone_id: 0 for z in zones}
    runtime = GatewayRuntime()

    # held_clear: Act forced zone normal until trace excursion ends
    held_clear = {z.zone_id: False for z in zones}
    # episode tracking from TRACE edges only
    prev_trace = {z.zone_id: 0 for z in zones}
    ep_start: Dict[int, Optional[int]] = {z.zone_id: None for z in zones}
    ep_served_flag: Dict[int, bool] = {z.zone_id: False for z in zones}
    stats = {z.zone_id: EpisodeStats() for z in zones}

    regret = 0.0
    acts = 0
    rr_idx = 0
    contend = 0
    disagree = 0
    disagree_ok = 0

    # separate rng only to synthesize post-reset normal readings
    rng_clear = random.Random(mismatch_noise_rng_seed + 99)

    for t, step in enumerate(trace):
        effective_c: Dict[int, int] = {}
        for z in zones:
            zid = z.zone_id
            # release hold when nature's excursion ends
            if held_clear[zid] and step.latent[zid] == 0:
                held_clear[zid] = False
            effective_c[zid] = 0 if held_clear[zid] else step.latent[zid]

            # trace episode open/close
            if step.latent[zid] == 1 and prev_trace[zid] == 0:
                ep_start[zid] = t
                ep_served_flag[zid] = False
                stats[zid].opened += 1
            if step.latent[zid] == 0:
                ep_start[zid] = None
                ep_served_flag[zid] = False
            prev_trace[zid] = step.latent[zid]

        # observations from effective state (not raw trace latent if held clear)
        for z in zones:
            zid = z.zone_id
            if step.delivered[zid]:
                if held_clear[zid]:
                    reading = gen_reading(0, rng_clear, mismatch=True)
                else:
                    reading = step.reading_if_latent[zid]
                beliefs[zid].update(*reading)
            else:
                beliefs[zid].predict(1)

        n_exc = sum(1 for z in zones if effective_c[z.zone_id] == 1)
        actions, rr_idx, bajis_i, maxq_i, top_gap = pick_actions(
            policy, zones, beliefs, unmet, rr_idx, effective_c, cfg, runtime
        )

        if (
            policy == "bajis"
            and n_exc >= 2
            and bajis_i is not None
            and maxq_i is not None
            and top_gap >= 0.05
        ):
            contend += 1
            if bajis_i != maxq_i:
                disagree += 1
                if effective_c[bajis_i] == 1:
                    disagree_ok += 1

        for z in zones:
            zid = z.zone_id
            a = actions[zid]
            c = effective_c[zid]
            regret += instantaneous_regret(a, c, z.weight)
            if a == Action.ACT:
                acts += 1
                beliefs[zid].q = 0.05
                beliefs[zid].q_at_last_obs = 0.05
                beliefs[zid].delta = 0
                held_clear[zid] = True
                if ep_start[zid] is not None and not ep_served_flag[zid]:
                    ep_served_flag[zid] = True
                    stats[zid].served += 1
                    stats[zid].time_to_act.append(float(t - ep_start[zid]))

    opened = sum(s.opened for s in stats.values())
    served = sum(s.served for s in stats.values())
    # clamp served <= opened
    served = min(served, opened)
    tti = [x for s in stats.values() for x in s.time_to_act]
    return RunResult(
        policy=policy,
        regret_per_step=regret / len(trace),
        acts_per_step=acts / len(trace),
        episodes_opened=opened,
        episodes_served=(served / opened) if opened else 1.0,
        mean_tti=(sum(tti) / len(tti)) if tti else float("nan"),
        disagree_gap=(disagree / contend) if contend else float("nan"),
        disagree_correct=(disagree_ok / disagree) if disagree else float("nan"),
    )


def mean_ci(xs: List[float]) -> Tuple[float, float]:
    xs = [x for x in xs if not math.isnan(x)]
    if not xs:
        return float("nan"), float("nan")
    m = sum(xs) / len(xs)
    if len(xs) < 2:
        return m, float("nan")
    var = sum((x - m) ** 2 for x in xs) / (len(xs) - 1)
    se = math.sqrt(var / len(xs))
    return m, 1.96 * se


def main() -> None:
    steps = 200
    loss_p = 0.3
    seeds = list(range(10))
    hetero = True
    mismatch = True
    zones = make_zones(hetero)
    policies = ["bajis", "max_q", "age_first", "round_robin", "oracle"]

    # verify episode count from traces
    total_eps = 0
    for seed in seeds:
        tr = build_trace(zones, steps, loss_p, seed, mismatch)
        total_eps += count_trace_episodes(tr, [z.zone_id for z in zones])

    print(
        "Sanity harness v2 (NOT paper evidence) | "
        f"N=3 steps={steps} p_loss={loss_p} hetero={hetero} mismatch={mismatch}"
    )
    print(f"trace excursion episodes across seeds: {total_eps}")
    print(
        f"{'policy':12s}  regret±CI   acts/step  ep_served±CI  mean_tti  "
        f"disagree@gap  correct"
    )

    rows = []
    for policy in policies:
        regs, acts, servs, ttis, dis, cor = [], [], [], [], [], []
        opened_sum = 0
        for seed in seeds:
            trace = build_trace(zones, steps, loss_p, seed, mismatch)
            r = run_on_trace(policy, zones, trace, mismatch_noise_rng_seed=seed)
            regs.append(r.regret_per_step)
            acts.append(r.acts_per_step)
            servs.append(r.episodes_served)
            ttis.append(r.mean_tti)
            opened_sum += r.episodes_opened
            if not math.isnan(r.disagree_gap):
                dis.append(r.disagree_gap)
            if not math.isnan(r.disagree_correct):
                cor.append(r.disagree_correct)
        rm, rci = mean_ci(regs)
        am, _ = mean_ci(acts)
        sm, sci = mean_ci(servs)
        tm, _ = mean_ci(ttis)
        dm, dci = mean_ci(dis)
        cm, _ = mean_ci(cor)
        print(
            f"{policy:12s}  {rm:5.3f}±{rci:4.3f}  {am:8.3f}  "
            f"{sm:5.3f}±{sci:4.3f}  {tm:7.2f}  "
            f"{('n/a' if math.isnan(dm) else f'{dm:.2f}±{dci:.2f}'):>12s}  "
            f"{('' if math.isnan(cm) else f'{cm:.2f}')}"
        )
        rows.append(
            {
                "policy": policy,
                "regret_mean": f"{rm:.4f}",
                "regret_ci95": f"{rci:.4f}",
                "acts_per_step": f"{am:.4f}",
                "ep_served_mean": f"{sm:.4f}",
                "mean_tti": f"{tm:.4f}",
                "episodes_opened_sum": opened_sum,
                "trace_episodes_all_seeds": total_eps,
                "disagree_gap05": "" if math.isnan(dm) else f"{dm:.4f}",
                "disagree_correct_frac": "" if math.isnan(cm) else f"{cm:.4f}",
                "note": "sanity_only_fair_baselines_v2",
            }
        )

    out = Path(__file__).resolve().parents[1] / "data" / "synthetic_sanity_v2.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {out}")
    print("Do not send this table to Sir as a BAJIS result.")


if __name__ == "__main__":
    main()
