"""Zone 1 of heldout1: v1 vs v2 learned baseline and belief, both with the gateway's built-in default
likelihoods (what the live Pi ran). Inputs: figures/heldout1_trace_v{1,2}_live_defaults.csv, events.csv"""
import csv, datetime as dt
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from matplotlib.lines import Line2D; from matplotlib.patches import Patch
Z = "1"; t0 = dt.datetime(2026,12,9,21,5,tzinfo=dt.timezone.utc); t1 = dt.datetime(2026,12,9,22,30,tzinfo=dt.timezone.utc)
m = lambda s: (dt.datetime.fromisoformat(s + ":00+00:00") - t0).total_seconds()/60
tr = {v: [r for r in csv.DictReader(open(f"figures/heldout1_trace_{v}_live_defaults.csv")) if r["zone"] == Z] for v in ("v1","v2")}
ev = list(csv.DictReader(open("data/DHT_heldout1_pi/from_pi/events.csv"))); op = {}; heat = []
for e in ev:
    k = (e["kind"], e["note"])
    if e["start_or_end"] == "start": op[k] = (e["zone"], e["utc_time"])
    else:
        z, a = op.pop(k)
        if e["kind"] == "dry_heat" and z == Z:
            f = lambda s: (dt.datetime.fromisoformat(s.replace("Z","+00:00")) - t0).total_seconds()/60
            heat.append((f(a), f(e["utc_time"])))
C = {"T": "#0072B2", "v1": "#D55E00", "v2": "#009E73", "heat": "#E69F00"}
plt.rcParams.update({"font.size": 7, "font.family": "serif", "axes.linewidth": 0.6, "pdf.fonttype": 42})
fig, (a1, a2) = plt.subplots(2, 1, figsize=(3.5, 2.55), sharex=True, gridspec_kw={"height_ratios": [1.7, 1], "hspace": 0.1})
for ax in (a1, a2):
    for a, b in heat: ax.axvspan(a, b, color=C["heat"], alpha=0.28, lw=0)
r1 = [x for x in tr["v1"] if 0 <= m(x["minute_utc"]) <= m("2026-12-09T22:30")]
xs = [m(x["minute_utc"]) for x in r1]
ys=[float(x["T"]) for x in r1]; X=[];Y=[]
for i,(x,y) in enumerate(zip(xs,ys)):
    if i and x-xs[i-1]>1.5: X.append(float("nan")); Y.append(float("nan"))
    X.append(x); Y.append(y)
a1.plot(X, Y, color=C["T"], lw=0.7)
for v, ls in (("v1", "--"), ("v2", "-")):
    rr = [x for x in tr[v] if 0 <= m(x["minute_utc"]) <= 85]
    a1.plot([m(x["minute_utc"]) for x in rr], [float(x["mu_t"]) for x in rr], color=C[v], lw=1.3, ls=ls)
    a2.step([m(x["minute_utc"]) for x in rr], [float(x["q"]) for x in rr], where="post", color=C[v], lw=1.0, ls=ls)
a1.axhline(30, color="k", lw=0.4, ls=":")
a1.set_ylabel("°C"); a1.set_ylim(15, 45); a1.set_yticks([20, 30, 40])
a2.set_ylabel("belief $q$"); a2.set_ylim(-0.05, 1.05); a2.set_yticks([0, 0.5, 1])
a2.set_xlabel("Minutes from 21:05 UTC (zone 1, heldout1)"); a2.set_xlim(0, 85)
for ax in (a1, a2):
    ax.spines["top"].set_visible(False); ax.spines["right"].set_visible(False)
h = [Line2D([], [], color=C["T"], lw=0.7, label="reading $T$"),
     Line2D([], [], color=C["v1"], ls="--", lw=1.3, label="v1 baseline $\\mu$ / $q$"),
     Line2D([], [], color=C["v2"], lw=1.3, label="v2 baseline $\\mu$ / $q$"),
     Patch(color=C["heat"], alpha=0.28, label="dry heat")]
a1.legend(handles=h, loc="upper left", ncol=2, frameon=False, fontsize=6, bbox_to_anchor=(0, 1.18))
fig.savefig("overleaf/v2/figs/fig_baseline_v1v2.pdf", bbox_inches="tight"); fig.savefig("overleaf/v2/figs/fig_baseline_v1v2.png", dpi=220, bbox_inches="tight")
print("ok")
