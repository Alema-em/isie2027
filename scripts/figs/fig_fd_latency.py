"""(a) quiet-night false dispatches, BAJIS fixed vs learned baseline (figures/ext_quiet_fd_learnbase.csv)
(b) scheduler time per decision step on the Raspberry Pi vs number of zones (figures/latency_pi.csv)"""
import csv, statistics as st
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
plt.rcParams.update({"font.size": 7, "font.family": "serif", "axes.linewidth": 0.6, "pdf.fonttype": 42})
fd = list(csv.DictReader(open("figures/ext_quiet_fd_learnbase.csv")))
lat = list(csv.DictReader(open("figures/latency_pi.csv")))
fig, (a, b) = plt.subplots(1, 2, figsize=(3.5, 1.75), gridspec_kw={"wspace": 0.55, "width_ratios": [1.15, 1]})
ps = ["0.0", "0.1", "0.3"]; C = {"BAJIS fixed": "#D55E00", "BAJIS learned": "#009E73"}
wdt = 0.36
for j, pol in enumerate(C):
    m = [st.mean(float(o["FD"]) for o in fd if o["p"] == p and o["policy"] == pol) for p in ps]
    lo = [m[i] - min(float(o["FD"]) for o in fd if o["p"] == p and o["policy"] == pol) for i, p in enumerate(ps)]
    hi = [max(float(o["FD"]) for o in fd if o["p"] == p and o["policy"] == pol) - m[i] for i, p in enumerate(ps)]
    x = [i + (j - 0.5) * wdt for i in range(3)]
    a.bar(x, m, wdt, color=C[pol], yerr=[lo, hi], capsize=1.5, error_kw={"lw": 0.5}, label=pol.replace("BAJIS ", "") + " baseline")
    for xi, mi, h in zip(x, m, hi): a.text(xi, mi + h + 0.25, f"{mi:.1f}".rstrip("0").rstrip("."), ha="center", fontsize=5.5)
a.set_xticks(range(3)); a.set_xticklabels(["0", "0.1", "0.3"]); a.set_xlabel("injected loss $p$")
a.set_ylabel("false dispatches\n(quiet, 5.9 h)"); a.set_ylim(0, 10); a.set_yticks([0, 2, 4, 6])
a.legend(frameon=False, fontsize=6, loc="upper right", handlelength=1)
a.set_title("(a)", fontsize=7, loc="left")
N = [int(r["N"]) for r in lat]; mu = [float(r["mean_us"]) / 1000 for r in lat]
b.plot(N, mu, "o-", color="#0072B2", ms=2.5, lw=0.9)
b.set_xlabel("zones $N$"); b.set_ylabel("time per step (ms)"); b.set_xticks([3, 24, 48, 96])
b.set_ylim(0, 2.3); b.set_title("(b)", fontsize=7, loc="left")
b.annotate(f"{round(float(lat[1]['mean_us']))} $\\mu$s at $N{{=}}3$", (3, mu[1]), (20, 1.5), fontsize=6,
           arrowprops={"arrowstyle": "-", "lw": 0.4})
for ax in (a, b): ax.spines["top"].set_visible(False); ax.spines["right"].set_visible(False)
fig.savefig("overleaf/v2/figs/fig_fd_latency.pdf", bbox_inches="tight"); fig.savefig("overleaf/v2/figs/fig_fd_latency.png", dpi=230, bbox_inches="tight")
print("ok")
