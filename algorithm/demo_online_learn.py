"""Online p̂ + (a,b) — ILLUSTRATION at fixed (q, δ), not a field experiment.

1) Burn-in: p̂ tracks true Bernoulli loss; (a,b) move from the prior with soft counts.
2) At equal (q, delta), higher p̂ → lower EVI → Query gate fails first on the lossy zone.

python algorithm/demo_online_learn.py
"""

from __future__ import annotations

import csv
import random
from pathlib import Path

from bajis import (
    Action,
    BajisConfig,
    GatewayRuntime,
    ZoneConfig,
    ZoneState,
    schedule,
    evi,
    p_reply,
)
from belief import ZoneBelief
from cq_sweep import K_BUSY

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "figures" / "online_learn_query_by_loss.csv"


def main() -> None:
    rng = random.Random(7)
    losses = {1: 0.1, 2: 0.3, 3: 0.5}
    zones = [
        ZoneConfig(1, "low_loss", 1.0, a=0.05, b=0.20),
        ZoneConfig(2, "mid_loss", 1.0, a=0.05, b=0.20),
        ZoneConfig(3, "high_loss", 1.0, a=0.05, b=0.20),
    ]
    beliefs = {
        z.zone_id: ZoneBelief.from_params_file(z.zone_id, a=z.a, b=z.b) for z in zones
    }

    # --- Burn-in: learn p̂ and (a,b) ---
    for _ in range(300):
        for z in zones:
            bel = beliefs[z.zone_id]
            T, RH = 24.0 + rng.gauss(0, 0.3), 50.0 + rng.gauss(0, 1.0)
            if rng.random() >= losses[z.zone_id]:
                bel.update(T, RH, use_rh=True)
            else:
                bel.predict(1, count_link=True)

    print("after burn-in:")
    evis = {}
    for z in zones:
        bel = beliefs[z.zone_id]
        ev = evi(0.25, 1.0, p_reply(bel.p_hat, 2))
        evis[z.zone_id] = ev
        print(
            f"  z{z.zone_id} p_true={losses[z.zone_id]:.1f}  "
            f"p_hat={bel.p_hat:.3f}  a={bel.a:.3f}  b={bel.b:.3f}  "
            f"EVI(q=0.25)={ev:.4f}"
        )
        bel.learn_online = False

    # C_q between low-loss and high-loss EVI
    c_q = 0.5 * (evis[1] + evis[3])
    cfg = BajisConfig(inspect_duration_K=K_BUSY, c_query=c_q)
    print(f"C_q set between EVIs: {c_q:.4f}")

    # --- Equal state, many steps: only p̂ differs ---
    n_steps = 100
    n_query = {z.zone_id: 0 for z in zones}
    rt = GatewayRuntime()
    for _ in range(n_steps):
        states = {}
        for z in zones:
            bel = beliefs[z.zone_id]
            z.a, z.b = bel.a, bel.b
            states[z.zone_id] = ZoneState(
                q=0.25,
                delta=2,
                unmet=0,
                q_at_last_obs=0.25,
                query_fail_streak=0,
                queried_since_obs=False,
                p_hat=bel.p_hat,
            )
        for r in schedule(states, zones, cfg, rt):
            if r.action == Action.QUERY:
                n_query[r.zone_id] += 1

    OUT.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    print("\nequal (q=0.25, delta=2); Query iff EVI > C_q:")
    print("zone  p_hat  EVI  queries")
    for z in zones:
        bel = beliefs[z.zone_id]
        rows.append(
            {
                "zone_id": z.zone_id,
                "name": z.name,
                "p_true": losses[z.zone_id],
                "p_hat": round(bel.p_hat, 4),
                "a_hat": round(bel.a, 4),
                "b_hat": round(bel.b, 4),
                "evi_at_q0.25": round(evis[z.zone_id], 5),
                "C_q": round(c_q, 5),
                "queries": n_query[z.zone_id],
                "query_rate": round(n_query[z.zone_id] / n_steps, 4),
                "n_steps": n_steps,
            }
        )
        print(
            f"{z.zone_id:4d}  {bel.p_hat:.3f}  {evis[z.zone_id]:.4f}  {n_query[z.zone_id]}"
        )

    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    assert evis[1] > evis[3]
    assert n_query[1] > n_query[3], (
        f"expected low-p̂ queried more than high-p̂; got {n_query[1]} vs {n_query[3]}"
    )
    assert abs(beliefs[1].p_hat - 0.1) < 0.08
    assert abs(beliefs[3].p_hat - 0.5) < 0.12
    print(f"wrote {OUT}")
    print("OK: illustration only — at fixed (q, delta), higher p-hat yields fewer Queries.")


if __name__ == "__main__":
    main()
