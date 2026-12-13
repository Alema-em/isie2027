"""heldout3 outage close-up: live v2.2 belief q and belief age per zone, with replayed threshold/watchdog dispatches.
Usage: python fig_outage.py <session_dir_with_events_header> <acts_csv> <out.pdf>"""
import csv, sys, datetime as dt
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt, matplotlib.dates as mdates
from matplotlib.lines import Line2D; from matplotlib.patches import Patch
D, ACTS, OUT = sys.argv[1:4]
P = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
dec = list(csv.DictReader(open(D + "/decisions.csv"))); ev = list(csv.DictReader(open(D + "/events.csv")))
acts = list(csv.DictReader(open(ACTS)))
op = {}; win = []
for e in ev:
    k = (e["kind"], e["note"])
    if e["start_or_end"] == "start": op[k] = (e["zone"], P(e["utc_time"]))
    elif k in op: z, a = op.pop(k); win.append((e["kind"], z, a, P(e["utc_time"])))
t0, t1 = P("2026-12-13T01:31:00Z"), P("2026-12-13T02:00:00Z")
ZC = {"1": "#0072B2", "2": "#E69F00", "3": "#009E73"}
plt.rcParams.update({"font.size": 7, "font.family": "serif", "axes.linewidth": 0.5, "pdf.fonttype": 42})
fig, (a1, a2, a3) = plt.subplots(3, 1, figsize=(3.5, 3.0), sharex=True, gridspec_kw={"height_ratios": [1, 1, 0.55], "hspace": 0.12})
for ax in (a1, a2, a3):
    for kind, z, a, b in win:
        if kind == "gateway_stop": ax.axvspan(a, b, color="#56B4E9", alpha=0.22, lw=0)
        if kind == "dry_heat" and P("2026-12-13T01:30Z") < a < t1: ax.axvspan(a, b, color="#E69F00", alpha=0.25, lw=0)
mk = {"1": "o", "2": "^", "3": "D"}
for z in "123":
    r = sorted((P(d["utc"]), float(d["q"]), float(d["delta"])) for d in dec if d["zone_id"] == z and t0 <= P(d["utc"]) <= t1)
    a1.plot([x for x, _, _ in r], [q for _, q, _ in r], color=ZC[z], lw=1.0, marker=mk[z], ms=2.2, label=f"zone {z}")
    a2.plot([x for x, _, _ in r], [d for _, _, d in r], color=ZC[z], lw=1.0, marker=mk[z], ms=2.2)
a1.set_ylabel("belief $q$"); a1.set_ylim(-0.05, 1.08); a1.set_yticks([0, 0.5, 1])
a2.set_ylabel("age $\\Delta$ (min)"); a2.set_yticks([0, 5, 10, 15])
lanes = [("Threshold", "Threshold"), ("Threshold + watchdog", "Watchdog"), ("BAJIS live", "BAJIS v2.2")]
for row, (key, lab) in enumerate(lanes):
    y = len(lanes) - 1 - row
    for r in acts:
        if r["policy"] != key: continue
        x = P(r["utc_minute"] + ":30+00:00")
        if not (t0 <= x <= t1): continue
        out = any(k == "gateway_stop" and a <= x <= b for k, _, a, b in win)
        a3.plot([x, x], [y - 0.3, y + 0.3], color="#D55E00" if out else "#1a1a1a", lw=1.6, zorder=5)
a3.set_yticks(range(3)); a3.set_yticklabels([l for _, l in lanes][::-1], fontsize=6); a3.set_ylim(-0.6, 2.6); a3.tick_params(axis="y", length=0)
for ax in (a1, a2, a3):
    ax.spines["top"].set_visible(False); ax.spines["right"].set_visible(False)
a3.spines["left"].set_visible(False)
a3.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M")); a3.xaxis.set_major_locator(mdates.MinuteLocator(byminute=range(0, 60, 5)))
a3.set_xlabel("UTC, 13 Dec 2026", labelpad=1); a1.set_xlim(t0, t1)
h = [Line2D([], [], color=ZC[z], marker=mk[z], ms=2.5, lw=1, label=f"zone {z}") for z in "123"] + \
    [Patch(color="#E69F00", alpha=0.3, label="heat"), Patch(color="#56B4E9", alpha=0.3, label="Wi-Fi off"),
     Line2D([], [], color="#D55E00", lw=1.5, label="dispatch, Wi-Fi off")]
fig.legend(handles=h, loc="upper center", ncol=3, frameon=False, fontsize=6, bbox_to_anchor=(0.55, 1.0), columnspacing=0.8, handlelength=1.5)
fig.savefig(OUT, bbox_inches="tight"); fig.savefig(OUT.replace(".pdf", ".png"), dpi=240, bbox_inches="tight"); print("ok")
