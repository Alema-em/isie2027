"""Hero scorecard: every policy on one held-out session, scenario by scenario.
Replay on a 60 s grid of the live rx_log (a zone 'reports' in a minute if any valid packet arrived).
Baselines share one inspector, busy K=3 steps after each Act, budget 1 per step.
Usage: python scripts/figs/hero_heldout.py <session_from_pi_dir> <out.csv>"""
import csv, sys, datetime as dt, statistics as st
D = sys.argv[1]; OUT = sys.argv[2]
K, LIM, WD = 3, 30.0, 2
W = {"1": 1.5, "2": 1.0, "3": 0.7}
def ts(s): return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
def minute(t): return t.replace(second=0, microsecond=0)
rx = [r for r in csv.DictReader(l.replace("\0", "") for l in open(D+"/rx_log.csv", errors="ignore"))
      if r.get("T") and r.get("read_ok") == "1"]
dec = list(csv.DictReader(open(D+"/decisions.csv")))
ev = list(csv.DictReader(open(D+"/events.csv")))
zones = ["1", "2", "3"]
t0 = minute(min(ts(r["utc"]) for r in rx)); t1 = minute(max(ts(r["utc"]) for r in rx))
n = int((t1 - t0).total_seconds() // 60) + 1
grid = [t0 + dt.timedelta(minutes=k) for k in range(n)]
lane = {z: [None]*n for z in zones}
acc = {}
for r in rx:
    k = int((minute(ts(r["utc"])) - t0).total_seconds() // 60)
    acc.setdefault((r["zone_id"], k), []).append(float(r["T"]))
for (z, k), v in acc.items():
    if z in lane: lane[z][k] = st.mean(v)
# events
op = {}; heats = []; unplugs = []; outages = []
for e in ev:
    key = (e["kind"], e["note"])
    if e["start_or_end"] == "start": op[key] = (e["zone"], ts(e["utc_time"]))
    else:
        z, a = op.pop(key); b = ts(e["utc_time"])
        {"dry_heat": heats, "gateway_stop": outages, "heat_unplug": unplugs, "node_unplug": unplugs}.get(e["kind"], []).append((e["note"], z, a, b))
def k_of(t): return int((minute(t) - t0).total_seconds() // 60)
def run_baseline(watchdog):
    last = {z: None for z in zones}; silent = {z: 0 for z in zones}; busy = 0; acts = []
    for k in range(n):
        for z in zones:
            if lane[z][k] is None: silent[z] += 1
            else: silent[z] = 0; last[z] = lane[z][k]
        if busy == 0:
            c = [z for z in zones if last[z] is not None and last[z] >= LIM]
            if not c and watchdog: c = [z for z in zones if silent[z] >= WD]
            if c:
                z = max(c, key=lambda z: (silent[z] if watchdog and last[z] is not None and last[z] < LIM else 0, W[z]))
                acts.append((k, z)); busy = K
        busy = max(0, busy - 1)
    return acts
live = [(k_of(ts(d["utc"])), d["zone_id"]) for d in dec if d["action"] == "act"]
pol = {"Threshold": run_baseline(False), "Threshold + watchdog": run_baseline(True), "BAJIS live": live}
rows = []
for name, acts in pol.items():
    used = set()
    caught, delays = 0, []
    for note, z, a, b in heats:
        hot = [k for k in range(k_of(a), min(n, k_of(b) + 3)) if lane[z][k] is not None and lane[z][k] >= LIM]
        on = hot[0] if hot else k_of(a)
        hit = [(k, zz) for (k, zz) in acts if zz == z and on <= k <= k_of(b) + 2]
        if hit: caught += 1; delays.append(hit[0][0] - on); used.update(hit)
    up = []
    for note, z, a, b in unplugs:
        hit = [(k, zz) for (k, zz) in acts if zz == z and k_of(a) <= k <= k_of(b) + 2]
        up.append(f"{(hit[0][0]-k_of(a))} min" if hit else "none"); used.update(hit)
    out_acts = sum(1 for (k, zz) in acts for (_, _, a, b) in outages if k_of(a) <= k <= k_of(b))
    used.update((k, zz) for (k, zz) in acts for (_, _, a, b) in outages if k_of(a) <= k <= k_of(b))
    other = [x for x in acts if x not in used]
    hours = n / 60.0
    rows.append({"policy": name, "heat_caught": f"{caught}/{len(heats)}",
                 "median_delay_min": (st.median(delays) if delays else ""),
                 "unplug_to_act": "; ".join(up), "acts_in_outage": out_acts,
                 "other_acts": len(other), "acts_total": len(acts), "acts_per_h": round(len(acts)/hours, 1),
                 "minutes": n})
w = csv.DictWriter(open(OUT, "w", newline=""), fieldnames=list(rows[0]))
w.writeheader(); w.writerows(rows)
for r in rows: print(r)
print("grid", t0, "->", t1, "minutes", n, "heats", len(heats), "unplugs", [u[0] for u in unplugs], "outages", len(outages))
# per-dispatch listing for figures
with open(OUT.replace(".csv", "_acts.csv"), "w", newline="") as f:
    ww = csv.writer(f); ww.writerow(["policy", "utc_minute", "zone"])
    for name, acts in pol.items():
        for k, z in acts: ww.writerow([name, grid[k].strftime("%Y-%m-%dT%H:%M"), z])
