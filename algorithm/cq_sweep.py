"""C_q sweep on S1 quiet + fair delay harness (for S2 labels later).

Paper stance (STRENGTHEN_REPLY): do NOT use a synthetic delay panel as evidence.
S1 quiet → query-rate vs C_q only (or better: closed-form EVI threshold in prose).
Detection delay vs query rate waits for real S2 excursion labels.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from bajis import Action, BajisConfig, GatewayRuntime, ZoneConfig, ZoneState, schedule
from belief import ZoneBelief
from replay_compare import (
    ROOT,
    Sample,
    default_zones,
    load_rx,
    mask_lane,
    query_succeeds,
    run_belief,
    split_fit_eval,
    subsample_per_zone,
)
from threshold_gateway import LastValid, ThresholdLimits, periodic_poll_schedule

C_GRID = (0.02, 0.05, 0.1, 0.2)
OUT = ROOT / "figures"
K_BUSY = 3


def excursion_runs(flags: List[bool]) -> List[Tuple[int, int]]:
    """Contiguous True runs as (start, end_inclusive)."""
    runs: List[Tuple[int, int]] = []
    start: Optional[int] = None
    for i, f in enumerate(flags):
        if f and start is None:
            start = i
        elif not f and start is not None:
            runs.append((start, i - 1))
            start = None
    if start is not None:
        runs.append((start, len(flags) - 1))
    return runs


def run_belief_delay(
    lanes: Dict[int, List[Optional[Sample]]],
    raw_lanes: Dict[int, List[Sample]],
    zones: List[ZoneConfig],
    p_loss: float,
    seed: int,
    c_query: float,
    excursion: Dict[int, List[bool]],
) -> dict:
    """Belief+EVI with busy-K; one credit per contiguous excursion run."""
    import random

    rng = random.Random(seed + 17)
    beliefs = {z.zone_id: ZoneBelief(zone_id=z.zone_id, a=z.a, b=z.b) for z in zones}
    unmet = {z.zone_id: 0 for z in zones}
    fail_streak = {z.zone_id: 0 for z in zones}
    queried = {z.zone_id: False for z in zones}
    carry: Dict[int, Optional[Sample]] = {}
    rt = GatewayRuntime()
    cfg = BajisConfig(inspect_duration_K=K_BUSY, c_query=c_query)
    n_query = n_act = 0
    n_steps = max(len(v) for v in lanes.values()) if lanes else 0

    runs = {zid: excursion_runs(flags) for zid, flags in excursion.items()}
    run_i = {zid: 0 for zid in runs}
    credited = {zid: set() for zid in runs}  # run indices detected
    delays: List[int] = []

    for s in range(n_steps):
        states = {}
        for z in zones:
            lane = lanes[z.zone_id]
            rep = lane[s] if s < len(lane) else None
            if rep is None and z.zone_id in carry and carry[z.zone_id] is not None:
                rep = carry.pop(z.zone_id)
            elif z.zone_id in carry:
                carry.pop(z.zone_id, None)
            bel = beliefs[z.zone_id]
            if rep is None or rep[2] != 1 or rep[0] <= -100:
                bel.predict(1)
            else:
                bel.update(rep[0], rep[1])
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
                zid = r.zone_id
                # credit at most once per run
                for j, (a, b) in enumerate(runs.get(zid, [])):
                    if a <= s <= b and j not in credited[zid]:
                        credited[zid].add(j)
                        delays.append(s - a)
                        break
            elif r.action == Action.QUERY:
                n_query += 1
                if query_succeeds(p_loss, cfg.query_retries, rng):
                    queried[r.zone_id] = False
                    fail_streak[r.zone_id] = 0
                    raw = raw_lanes[r.zone_id]
                    if s + 1 < len(raw):
                        carry[r.zone_id] = raw[s + 1]
                else:
                    fail_streak[r.zone_id] += 1
                    queried[r.zone_id] = False

    n_exc = sum(len(v) for v in runs.values())
    n_det = sum(len(v) for v in credited.values())
    steps = max(1, n_steps * len(zones))
    return {
        "query_rate": n_query / steps,
        "act_rate": n_act / steps,
        "mean_delay": (sum(delays) / len(delays)) if delays else float("nan"),
        "n_detected": n_det,
        "n_missed": n_exc - n_det,
        "n_excursions": n_exc,
        "queries": n_query,
    }


def periodic_delay(
    lanes: Dict[int, List[Optional[Sample]]],
    raw_lanes: Dict[int, List[Sample]],
    zones: List[ZoneConfig],
    limits: ThresholdLimits,
    m: int,
    p_loss: float,
    seed: int,
    excursion: Dict[int, List[bool]],
) -> dict:
    """Periodic polling with busy-K and queries that actually deliver readings."""
    import random

    rng = random.Random(seed + 91)
    last: Dict[int, Optional[LastValid]] = {z.zone_id: None for z in zones}
    lims = {z.zone_id: limits for z in zones}
    carry: Dict[int, Optional[Sample]] = {}
    busy = 0
    n_query = n_act = 0
    n_steps = max(len(v) for v in lanes.values()) if lanes else 0
    runs = {zid: excursion_runs(flags) for zid, flags in excursion.items()}
    credited = {zid: set() for zid in runs}
    delays: List[int] = []

    for s in range(n_steps):
        if busy > 0:
            busy -= 1
        for z in zones:
            zid = z.zone_id
            if last[zid] is not None:
                last[zid].age_steps += 1
            lane = lanes[zid]
            rep = lane[s] if s < len(lane) else None
            # VoI: successful prior Query fills a lost scheduled report
            if rep is None and zid in carry and carry[zid] is not None:
                rep = carry.pop(zid)
            elif zid in carry:
                carry.pop(zid, None)
            if rep is not None and rep[2] == 1 and rep[0] > -100:
                last[zid] = LastValid(rep[0], rep[1], age_steps=0)

        actions = periodic_poll_schedule(zones, s, m, last, lims, budget=1)
        # Enforce shared inspector busy-K
        if busy > 0:
            for zid, a in list(actions.items()):
                if a == Action.ACT:
                    actions[zid] = Action.WAIT

        for zid, a in actions.items():
            if a == Action.ACT:
                n_act += 1
                busy = K_BUSY
                for j, (lo, hi) in enumerate(runs.get(zid, [])):
                    if lo <= s <= hi and j not in credited[zid]:
                        credited[zid].add(j)
                        delays.append(s - lo)
                        break
            elif a == Action.QUERY:
                n_query += 1
                # Query must buy information (same success model as belief)
                if query_succeeds(p_loss, retries=2, rng=rng):
                    raw = raw_lanes[zid]
                    if s + 1 < len(raw):
                        carry[zid] = raw[s + 1]

    n_exc = sum(len(v) for v in runs.values())
    n_det = sum(len(v) for v in credited.values())
    steps = max(1, n_steps * len(zones))
    return {
        "query_rate": n_query / steps,
        "mean_delay": (sum(delays) / len(delays)) if delays else float("nan"),
        "n_detected": n_det,
        "n_missed": n_exc - n_det,
        "n_excursions": n_exc,
        "queries": n_query,
        "acts": n_act,
    }


def write_csv(path: Path, rows: List[dict], fields: List[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})


def plot_quiet_only(quiet_rows: List[dict], out_dir: Path) -> None:
    """S1 quiet query rate vs C_q only. No synthetic delay panel."""
    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib missing — CSV only")
        return
    by_c: Dict[float, List[float]] = {}
    for r in quiet_rows:
        by_c.setdefault(float(r["c_query"]), []).append(float(r["query_rate"]))
    xs = sorted(by_c)
    ys = [sum(by_c[c]) / len(by_c[c]) for c in xs]
    lo = [min(by_c[c]) for c in xs]
    hi = [max(by_c[c]) for c in xs]
    fig, ax = plt.subplots(figsize=(4.2, 3.0))
    ax.plot(xs, ys, "o-", color="#0b6e4f")
    ax.fill_between(xs, lo, hi, color="#0b6e4f", alpha=0.15)
    ax.axvline(0.101, color="#888", ls="--", lw=1, label=r"EVI thresh.\ (zone 1)")
    ax.set_xlabel(r"$C_q$")
    ax.set_ylabel("Query rate (S1 quiet)")
    ax.set_title("Quiet baseline — query rate vs $C_q$")
    ax.legend(fontsize=8)
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    png = out_dir / "fig_cq_quiet_only.png"
    fig.savefig(png, dpi=160)
    print(f"wrote {png}  (do NOT use old fig_cq_sweep.png panel B)")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--rx", type=Path, default=ROOT / "data" / "S1_baseline" / "rx_log.csv")
    p.add_argument("--p-loss", type=float, default=0.3)
    p.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    p.add_argument(
        "--selftest-harness",
        action="store_true",
        help="Run fixed synthetic delay harness once (sanity; not paper evidence)",
    )
    args = p.parse_args()

    rows = load_rx(args.rx)
    _limits, eval_rows = split_fit_eval(rows)
    raw_lanes = subsample_per_zone(eval_rows)
    ids = sorted(raw_lanes.keys())
    zones = default_zones(ids)

    quiet_out: List[dict] = []
    for cq in C_GRID:
        for seed in args.seeds:
            lanes = {
                z: mask_lane(raw_lanes[z], "bernoulli", args.p_loss, seed + z) for z in ids
            }
            r = run_belief(lanes, raw_lanes, zones, args.p_loss, seed, c_query=cq)
            quiet_out.append(
                {
                    "c_query": cq,
                    "seed": seed,
                    "p_loss": args.p_loss,
                    "query_rate": round(r["query_rate"], 4),
                    "false_fault": r["false_fault"],
                    "false_dispatch": r["false_dispatch"],
                    "queries": r["queries"],
                }
            )
            print(
                f"S1 quiet Cq={cq} seed={seed}: q_rate={r['query_rate']:.3f} "
                f"FF={r['false_fault']} FD={r['false_dispatch']}"
            )

    write_csv(
        OUT / "cq_sweep_s1_quiet.csv",
        quiet_out,
        ["c_query", "seed", "p_loss", "query_rate", "false_fault", "false_dispatch", "queries"],
    )
    print(f"wrote {OUT / 'cq_sweep_s1_quiet.csv'}")
    plot_quiet_only(quiet_out, OUT)

    # Remove / supersede the invalid combined figure
    bad = OUT / "fig_cq_sweep.png"
    if bad.exists():
        bad.rename(OUT / "fig_cq_sweep_INVALID_panelB.png.bak")
        print(f"renamed invalid figure -> {bad.name}.bak")

    if args.selftest_harness:
        # one synthetic excursion for harness sanity only
        import random

        rng = random.Random(7)
        steps = 160
        raw: List[Sample] = []
        on: List[bool] = []
        for s in range(steps):
            excursion = 80 <= s < 100
            on.append(excursion)
            if excursion:
                T, RH = rng.gauss(34.0, 0.8), rng.gauss(74.0, 2.0)
            else:
                T, RH = rng.gauss(24.0, 0.4), rng.gauss(48.0, 1.2)
            raw.append((T, RH, 1, s))
        synth_raw = {1: raw}
        excursion = {1: on}
        assert len(excursion_runs(on)) == 1
        szones = default_zones([1])
        slim = ThresholdLimits(T_max=28.0, RH_max=60.0)
        lanes = {1: mask_lane(synth_raw[1], "bernoulli", args.p_loss, 0 + 1)}
        b = run_belief_delay(
            lanes, synth_raw, szones, args.p_loss, 0, 0.05, excursion
        )
        q = periodic_delay(
            lanes, synth_raw, szones, slim, 5, args.p_loss, 0, excursion
        )
        print(
            f"harness selftest: belief n_exc={b['n_excursions']} det={b['n_detected']} "
            f"delay={b['mean_delay']} | periodic n_exc={q['n_excursions']} "
            f"det={q['n_detected']} delay={q['mean_delay']}"
        )
        assert b["n_excursions"] == 1 and q["n_excursions"] == 1
        assert b["n_detected"] <= 1 and q["n_detected"] <= 1


if __name__ == "__main__":
    main()
