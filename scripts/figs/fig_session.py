"""Main results figure for one scripted session: per-zone readings, belief and live gateway actions,
plus a bottom panel showing when each policy dispatched the inspector.
Usage: python fig_session.py <session_from_pi_dir> <acts_csv> <out.pdf> <label_for_live>"""
import csv, sys, datetime as dt
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
D, ACTS, OUT, LIVE = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
P = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
rx = [r for r in csv.DictReader(l.replace("\0", "") for l in open(D + "/rx_log.csv", errors="ignore")) if r.get("T") and r.get("read_ok") == "1"]
dec = list(csv.DictReader(open(D + "/decisions.csv")))
ev = list(csv.DictReader(open(D + "/events.csv")))
acts = list(csv.DictReader(open(ACTS)))
t0 = min(P(d["utc"]) for d in dec); t1 = max(P(d["utc"]) for d in dec)
C = dict(T="#0072B2", q="#CC79A7", heat="#E69F00", unplug="#555555", ap="#56B4E9", loss="#B9A3D9", act="#D55E00", ok="#1a1a1a")
plt.rcParams.update({"font.size": 7, "font.family": "serif", "axes.linewidth": 0.5, "pdf.fonttype": 42,
                     "xtick.major.width": 0.5, "ytick.major.width": 0.5, "xtick.major.size": 2.5, "ytick.major.size": 2.5})
fig = plt.figure(figsize=(7.16, 4.35))
gs = fig.add_gridspec(4, 1, height_ratios=[1, 1, 1, 1.15], hspace=0.09)
axs = [fig.add_subplot(gs[i]) for i in range(4)]
for a in axs[1:]: a.sharex(axs[0])
op = {}; win = []
for e in ev:
    k = (e["kind"], e["note"])
    if e["start_or_end"] == "start": op[k] = (e["zone"], P(e["utc_time"]))
    elif k in op:
        z, a = op.pop(k); win.append((e["kind"], z, a, P(e["utc_time"])))
def shade(ax, zone):
    for kind, z, a, b in win:
        if kind == "gateway_stop": ax.axvspan(a, b, color=C["ap"], alpha=0.22, lw=0, zorder=0)
        elif kind == "loss_block": ax.axvspan(a, b, color=C["loss"], alpha=0.22, lw=0, zorder=0)
        elif z == zone and kind == "dry_heat": ax.axvspan(a, b, color=C["heat"], alpha=0.30, lw=0, zorder=0)
        elif z == zone and kind in ("heat_unplug", "node_unplug"):
            ax.axvspan(a, b, facecolor="none", edgecolor=C["unplug"], hatch="/////", lw=0, zorder=0.5)
names = {"1": "Zone 1 (electronics)", "2": "Zone 2 (paper)", "3": "Zone 3 (supplies)"}
for i, z in enumerate(["1", "2", "3"]):
    ax = axs[i]; shade(ax, z)
    pts = sorted((P(r["utc"]), float(r["T"])) for r in rx if r["zone_id"] == z and t0 - dt.timedelta(minutes=1) <= P(r["utc"]) <= t1)
    X, Y = [], []
    for j, (x, y) in enumerate(pts):
        if j and (x - pts[j-1][0]).total_seconds() > 90: X.append(None); Y.append(float("nan"))
        X.append(x); Y.append(y)
    X = [x if x is not None else X[k-1] for k, x in enumerate(X)]
    ax.plot(X, Y, color=C["T"], lw=0.8, zorder=3)
    ax.axhline(30, color="k", lw=0.45, ls=(0, (2, 2)), zorder=2)
    ax.set_ylim(15, 50); ax.set_yticks([20, 30, 40])
    ax.text(0.004, 0.05, names[z], transform=ax.transAxes, fontsize=6.5, va="bottom", fontweight="bold",
            bbox=dict(facecolor="white", edgecolor="none", pad=0.6, alpha=0.85), zorder=6)
    ax.set_ylabel("°C", labelpad=1)
    a2 = ax.twinx()
    dz = sorted((P(d["utc"]), float(d["q"]), d["action"]) for d in dec if d["zone_id"] == z)
    a2.fill_between([x for x, _, _ in dz], [q for _, q, _ in dz], step="post", color=C["q"], alpha=0.28, lw=0, zorder=1)
    a2.step([x for x, _, _ in dz], [q for _, q, _ in dz], where="post", color=C["q"], lw=0.6, zorder=1)
    a2.set_ylim(0, 1.6); a2.set_yticks([0, 1]); a2.tick_params(axis="y", colors=C["q"], labelsize=6, pad=1)
    a2.set_ylabel("belief $q$", color=C["q"], fontsize=6.5, labelpad=1)
    for x, q, a in dz:
        if a == "query": ax.plot(x, 46.5, marker="v", color=C["ok"], ms=3.6, ls="none", zorder=5)
        if a == "act": ax.plot(x, 46.5, marker="*", color=C["act"], mec="k", mew=0.3, ms=7.5, ls="none", zorder=5)
    for s in ("top",): ax.spines[s].set_visible(False); a2.spines[s].set_visible(False)
    plt.setp(ax.get_xticklabels(), visible=False)
# bottom: who dispatched when
ax = axs[3]; shade(ax, None)
import os
POLS = os.environ.get("POLS")
pols = [tuple(x.split("=")) for x in POLS.split(";")] if POLS else [("Threshold", "Threshold"), ("Threshold + watchdog", "Watchdog"), ("BAJIS live", LIVE)]
outs = [(a, b) for kind, _, a, b in win if kind == "gateway_stop"]
for row, (key, lab) in enumerate(pols):
    y = len(pols) - 1 - row
    for r in acts:
        if r["policy"] != key: continue
        x = P(r["utc_minute"] + ":30+00:00")
        bad = any(a <= x <= b for a, b in outs)
        ax.plot([x, x], [y - 0.32, y + 0.32], color=C["act"] if bad else C["ok"], lw=1.6 if bad else 1.1, solid_capstyle="butt")
        ax.text(x, y + 0.36, r["zone"], ha="center", va="bottom", fontsize=4.8, color="#444444")
    ax.text(t1 + dt.timedelta(minutes=0.8), y, f"{sum(1 for r in acts if r['policy']==key)} dispatches", va="center", fontsize=6)
ax.set_yticks(range(len(pols))); ax.set_yticklabels([lab for _, lab in pols][::-1]); ax.set_ylim(-0.6, len(pols) - 0.25)
ax.tick_params(axis="y", length=0)
for s in ("top", "right", "left"): ax.spines[s].set_visible(False)
ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M")); ax.xaxis.set_major_locator(mdates.MinuteLocator(byminute=range(0, 60, 10)))
ax.set_xlabel("UTC, " + t0.strftime("%d %b %Y"), labelpad=2)
axs[0].set_xlim(t0 - dt.timedelta(minutes=1), t1 + dt.timedelta(minutes=0.5))
h = [Line2D([], [], color=C["T"], lw=0.8, label="reading $T$"),
     Patch(facecolor=C["q"], alpha=0.35, label="belief $q$"),
     Line2D([], [], color="k", lw=0.5, ls=(0, (2, 2)), label="30 °C limit"),
     Patch(color=C["heat"], alpha=0.35, label="dry heat"),
     Patch(facecolor="white", edgecolor=C["unplug"], hatch="/////", label="node unplugged"),
     Patch(color=C["ap"], alpha=0.3, label="Wi-Fi off"),
     Patch(color=C["loss"], alpha=0.3, label="50% loss"),
     Line2D([], [], marker="v", color=C["ok"], ls="none", ms=3.6, label="query"),
     Line2D([], [], marker="*", color=C["act"], mec="k", mew=0.3, ls="none", ms=7, label="dispatch"),
     Line2D([], [], color=C["act"], lw=1.6, label="dispatch while Wi-Fi off")]
fig.legend(handles=h, loc="upper center", ncol=10, frameon=False, fontsize=6, handlelength=1.4, columnspacing=0.9, bbox_to_anchor=(0.5, 0.995))
fig.savefig(OUT, bbox_inches="tight"); fig.savefig(OUT.replace(".pdf", ".png"), dpi=220, bbox_inches="tight")
print("wrote", OUT)
