"""S1 quiet: false dispatches for n_f=1 vs n_f=2 (Table I ablation)."""

from __future__ import annotations

import argparse
from pathlib import Path

from replay_compare import (
    ROOT,
    default_zones,
    load_rx,
    mask_lane,
    run_belief,
    split_fit_eval,
    subsample_per_zone,
)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--rx", type=Path, default=ROOT / "data" / "S1_baseline" / "rx_log.csv")
    p.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    p.add_argument("--p-loss", type=float, nargs="+", default=[0.3, 0.5])
    args = p.parse_args()

    rows = load_rx(args.rx)
    _, eval_rows = split_fit_eval(rows)
    raw_lanes = subsample_per_zone(eval_rows)
    ids = sorted(raw_lanes.keys())
    zones = default_zones(ids)

    print("p_loss  n_f  seed  q_rate  FF  FD")
    summary = {}
    for p_loss in args.p_loss:
        for nf in (2, 1):
            fds = []
            qrs = []
            ffs = []
            for seed in args.seeds:
                lanes = {
                    z: mask_lane(raw_lanes[z], "bernoulli", p_loss, seed + z) for z in ids
                }
                r = run_belief(
                    lanes,
                    raw_lanes,
                    zones,
                    p_loss,
                    seed,
                    query_fail_act_threshold=nf,
                )
                fds.append(r["false_dispatch"])
                qrs.append(r["query_rate"])
                ffs.append(r["false_fault"])
                print(
                    f"{p_loss:5.1f}  {nf:3d}  {seed:4d}  {r['query_rate']:.4f}  "
                    f"{r['false_fault']:3d}  {r['false_dispatch']:3d}"
                )
            summary[(p_loss, nf)] = (qrs, ffs, fds)

    print("\nTable I ranges:")
    for p_loss in args.p_loss:
        qr2, ff2, fd2 = summary[(p_loss, 2)]
        qr1, ff1, fd1 = summary[(p_loss, 1)]
        print(
            f"p={p_loss}: q_rate {min(qr2):.2f}--{max(qr2):.2f}  "
            f"FF {min(ff2)}--{max(ff2)}  "
            f"FD n_f=2: {min(fd2)}--{max(fd2)}  "
            f"FD n_f=1: {min(fd1)}--{max(fd1)}"
        )


if __name__ == "__main__":
    main()
