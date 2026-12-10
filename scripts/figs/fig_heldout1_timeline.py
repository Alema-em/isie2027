"""Fig: held-out session DHT_heldout1_pi (live, heldout-v1). Reads only live logs."""
import csv, datetime as dt, sys
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
D = "data/DHT_heldout1_pi/from_pi/"
OUT = sys.argv[1] if len(sys.argv) > 1 else "overleaf/v2/figs/fig_heldout1_timeline.pdf"
def ts(s): return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
rx = [r for r in csv.DictReader(l.replace("\0", "") for l in open(D+"rx_log.csv", errors="ignore"))
      if r.get("T") and r.get("read_ok") == "1"]
dec = list(csv.DictReader(open(D+"decisions.csv")))
ev = list(csv.DictReader(open(D+"events.csv")))
t0 = ts("2026-12-09T21:05:00Z"); t1 = ts("2026-12-09T22:30:00Z")
m = lambda t: (t - t0).total_seconds() / 60.0
C = {"heat": "#E69F00", "unplug": "#7f7f7f", "ap": "#56B4E9", "T": "#0072B2", "q": "#CC79A7", "act": "#D55E00"}
plt.rcParams.update({"font.size": 7, "font.family": "serif", "axes.linewidth": 0.6,
                     "xtick.major.width": 0.6, "ytick.major.width": 0.6, "pdf.fonttype": 42})
fig, axs = plt.subplots(3, 1, figsize=(7.16, 3.3), sharex=True, gridspec_kw={"hspace": 0.12})
# windows
open_ = {}; wins = []
for e in ev:
    k = (e["kind"], e["note"])
    if e["start_or_end"] == "start": open_[k] = (e["zone"], ts(e["utc_time"]))
    else:
        z, a = open_.pop(k); wins.append((e["kind"], z, m(a), m(ts(e["utc_time"]))))
for zi, ax in enumerate(axs, start=1):
    z = str(zi)
    for kind, wz, a, b in wins:
        if kind == "gateway_stop":
            ax.axvspan(a, b, color=C["ap"], alpha=0.25, lw=0)
        elif wz == z:
            col = C["heat"] if kind == "dry_heat" else C["unplug"]
            ax.axvspan(a, b, color=col, alpha=0.30 if kind == "dry_heat" else 0.35, lw=0,
                       hatch=None if kind == "dry_heat" else "////")
    pts = [(m(ts(r["utc"])), float(r["T"])) for r in rx if r["zone_id"] == z and t0 <= ts(r["utc"]) <= t1]
    xs, ys = [], []
    for i, (x, y) in enumerate(pts):
        if i and x - pts[i-1][0] > 1.5: xs.append(float("nan")); ys.append(float("nan"))
        xs.append(x); ys.append(y)
    ax.plot(xs, ys, color=C["T"], lw=0.8)
    ax.axhline(30, color="k", lw=0.5, ls=":")
    ax.set_ylim(15, 50); ax.set_yticks([20, 30, 40])
    ax.set_ylabel(f"Zone {zi}\n$T$ (°C)", fontsize=7)
    ax2 = ax.twinx()
    dz = [d for d in dec if d["zone_id"] == z and t0 <= ts(d["utc"]) <= t1]
    ax2.step([m(ts(d["utc"])) for d in dz], [float(d["q"]) for d in dz], where="post", color=C["q"], lw=0.8)
    ax2.set_ylim(0, 1); ax2.set_yticks([0, 0.5, 1]); ax2.set_ylabel("$q$", color=C["q"], fontsize=7)
    ax2.tick_params(axis="y", colors=C["q"], labelsize=6)
    for d in dz:
        x = m(ts(d["utc"]))
        if d["action"] == "query":
            ax.plot(x, 46, marker="v", color="k", ms=3.5, ls="none")
        elif d["action"] == "act":
            ax.plot(x, 46, marker="*", color=C["act"], ms=7, ls="none", mec="k", mew=0.3)
    for s in ("top",): ax.spines[s].set_visible(False); ax2.spines[s].set_visible(False)
axs[-1].set_xlabel("Minutes from 21:05 UTC, 9 Dec 2026")
axs[-1].set_xlim(0, m(t1))
h = [Line2D([], [], color=C["T"], lw=0.8, label="Temperature"),
     Line2D([], [], color=C["q"], lw=0.8, label="Belief $q$"),
     Line2D([], [], color="k", ls=":", lw=0.5, label="30 °C label limit"),
     Patch(color=C["heat"], alpha=0.3, label="Dry heat"),
     Patch(facecolor=C["unplug"], alpha=0.35, hatch="////", label="Node unplugged"),
     Patch(color=C["ap"], alpha=0.25, label="Wi-Fi AP off"),
     Line2D([], [], marker="v", color="k", ls="none", ms=3.5, label="Query"),
     Line2D([], [], marker="*", color=C["act"], mec="k", mew=0.3, ls="none", ms=7, label="Act")]
fig.legend(handles=h, loc="upper center", ncol=8, frameon=False, fontsize=6.5, bbox_to_anchor=(0.5, 1.0))
fig.savefig(OUT, bbox_inches="tight"); fig.savefig(OUT.replace(".pdf", ".png"), dpi=200, bbox_inches="tight")
print("wrote", OUT)
