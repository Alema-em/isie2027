"""Quiet-night false dispatches, BAJIS (heldout-v2 code) with the normal baseline fixed vs learned online.
DHT_quiet second half (fit/eval split as in replay_compare), 60 s grid, Bernoulli loss, 10 seeds.
Usage: python quiet_fd_learn.py <v2_algorithm_dir> <out.csv>"""
import sys, csv, os
sys.path.insert(0, sys.argv[1]); os.chdir(os.path.dirname(sys.argv[1].rstrip("/")))
import belief, replay_compare as rc
orig = belief.ZoneBelief.from_params_file.__func__
MODE = {"learn": False}
def patched(cls, *a, **k):
    k["learn_baseline"] = MODE["learn"]; return orig(cls, *a, **k)
belief.ZoneBelief.from_params_file = classmethod(patched)
rc.ZoneBelief = belief.ZoneBelief
rows = rc.load_rx(rc.ROOT / "data" / "DHT_quiet" / "rx_log.csv") if (rc.ROOT / "data/DHT_quiet/rx_log.csv").exists() else None
from pathlib import Path
REPO = Path(sys.argv[3])
rows = rc.load_rx(REPO / "data" / "DHT_quiet" / "rx_log.csv")
limits, ev = rc.split_fit_eval(rows)
raw = rc.subsample_per_zone(ev); ids = sorted(raw); zones = rc.default_zones(ids)
out = []
for p in (0.0, 0.1, 0.3):
    for seed in range(10):
        lanes = {z: rc.mask_lane(raw[z], "bernoulli" if p > 0 else "none", p, seed + z) for z in ids}
        for learn in (False, True):
            MODE["learn"] = learn
            r = rc.run_belief(lanes, raw, zones, max(p, 0.01), seed)
            out.append({"p": p, "seed": seed, "policy": "BAJIS learned" if learn else "BAJIS fixed",
                        "FD": r["false_dispatch"], "acts": r["acts"], "queries": r["queries"]})
        t = rc.run_threshold(lanes, zones, limits, use_query=False)
        out.append({"p": p, "seed": seed, "policy": "Threshold", "FD": t["false_dispatch"], "acts": t["acts"], "queries": t["queries"]})
    print(p, "done")
hours = len(raw[ids[0]]) / 60
w = csv.DictWriter(open(sys.argv[2], "w", newline=""), fieldnames=list(out[0]) + ["hours"])
w.writeheader(); [w.writerow({**o, "hours": round(hours, 2)}) for o in out]
import statistics as st
for p in (0.0, 0.1, 0.3):
    for pol in ("BAJIS fixed", "BAJIS learned", "Threshold"):
        v = [o["FD"] for o in out if o["p"] == p and o["policy"] == pol]
        print(p, pol, "mean", st.mean(v), "min", min(v), "max", max(v))
print("hours", hours)
