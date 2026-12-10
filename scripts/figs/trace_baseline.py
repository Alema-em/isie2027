"""Replay a session's rx_log (last packet per zone-minute) through ZoneBelief from a given code tag.
Usage: python trace_baseline.py <algorithm_dir> <session_dir> <out.csv>"""
import sys, csv, math, datetime as dt
sys.path.insert(0, sys.argv[1]); from belief import ZoneBelief
D, OUT = sys.argv[2], sys.argv[3]
import os; os.chdir(sys.argv[1] + "/..")
bel = {z: ZoneBelief.from_params_file(z, a={1:0.03,2:0.06,3:0.08}[z], b={1:0.12,2:0.25,3:0.3}[z],
       learn_online=True, learn_baseline=True) for z in (1, 2, 3)}
rows = [r for r in csv.DictReader(l.replace("\0","") for l in open(D+"/rx_log.csv", errors="ignore"))
        if r.get("T") and r.get("read_ok") == "1"]
bym = {}
for r in rows:
    t = dt.datetime.fromisoformat(r["utc"]); bym[(int(r["zone_id"]), t.strftime("%Y-%m-%dT%H:%M"))] = (float(r["T"]), float(r["RH"]))
out = []; last = {}
for (z, m), (T, RH) in sorted(bym.items(), key=lambda kv: (kv[0][1], kv[0][0])):
    b = bel[z]
    if z in last:
        gap = int((dt.datetime.fromisoformat(m) - dt.datetime.fromisoformat(last[z])).total_seconds() // 60) - 1
        if gap > 0: b.predict(gap, count_link=False)
    b.update(T, RH, use_rh=not RH >= 99.5, count_link=False)
    out.append({"zone": z, "minute_utc": m, "T": T, "q": round(b.q, 4), "mu_t": round(b.normal.mu_t, 3), "sigma_t": round(math.sqrt(b.normal.var_t), 3)})
    last[z] = m
w = csv.DictWriter(open(OUT, "w", newline=""), fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
print(OUT, len(out))
