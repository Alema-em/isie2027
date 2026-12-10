"""DEVELOPMENT: full gateway replay on DHT_heldout1_pi (seen before v2.1).

Imports algorithm/ + dashboard params from tag heldout-v2.1 (LF blobs via
git show; never mutates that tree). Scores on the same 60 s grid / scenario
defs as scripts/figs/hero_heldout.py. Also runs a 15-min AP-off counterfactual
by dropping rows in a *copy* of rx (raw files untouched).

Outputs (local / gitignored figures/):
  figures/hero_heldout1_v2_dev.csv
  figures/outage15_counterfactual.csv

Usage:
  python scripts/figs/replay_v2_dev.py
"""

from __future__ import annotations

import csv
import hashlib
import shutil
import statistics as st
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TAG = "heldout-v2.1"
C_QUERY = 0.05
N_F = 2
K = 3
LIM = 30.0
WD = 2
W = {"1": 1.5, "2": 1.0, "3": 0.7}
ZONES = ["1", "2", "3"]
# Real AP-off window from events.csv (heldout1).
AP_START = datetime(2026, 12, 9, 21, 38, tzinfo=timezone.utc)
AP_END_REAL = datetime(2026, 12, 9, 21, 47, tzinfo=timezone.utc)
AP_END_CF15 = datetime(2026, 12, 9, 21, 53, tzinfo=timezone.utc)


def parse_utc(s: str) -> datetime:
    return datetime.fromisoformat(s.strip().replace("Z", "+00:00"))


def minute(t: datetime) -> datetime:
    return t.replace(second=0, microsecond=0)


def md5_prefix(data: bytes, n: int = 12) -> str:
    return hashlib.md5(data).hexdigest()[:n]


def export_heldout_v2(dest: Path) -> dict[str, str]:
    """Export TAG algorithm/dashboard as LF blobs (Windows git archive is CRLF-unsafe)."""
    import io
    import tarfile

    files = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", TAG, "algorithm", "dashboard"],
        cwd=ROOT,
        text=True,
    ).splitlines()
    dest.mkdir(parents=True, exist_ok=True)
    tar_path = dest.with_suffix(".tar")
    with tarfile.open(tar_path, "w") as tar:
        for rel in files:
            data = subprocess.check_output(["git", "show", f"{TAG}:{rel}"], cwd=ROOT)
            info = tarfile.TarInfo(name=rel)
            info.size = len(data)
            info.mode = 0o644
            tar.addfile(info, io.BytesIO(data))
    with tarfile.open(tar_path, "r") as tar:
        tar.extractall(dest)
    prefixes = {}
    for rel in (
        "algorithm/belief.py",
        "algorithm/bajis.py",
        "dashboard/server.py",
    ):
        blob = subprocess.check_output(["git", "show", f"{TAG}:{rel}"], cwd=ROOT)
        prefixes[rel] = md5_prefix(blob)
        print(f"md5 {prefixes[rel]}  {rel}")
    params = dest / "algorithm" / "belief_params.json"
    if not params.is_file():
        raise SystemExit(f"STOP: missing {params}")
    return prefixes


def load_rx(path: Path) -> list[dict]:
    raw = path.read_bytes().replace(b"\x00", b"")
    rows = list(csv.DictReader(raw.decode("utf-8", errors="replace").splitlines()))
    out = []
    for r in rows:
        if r.get("read_ok") != "1":
            continue
        try:
            float(r["T"])
        except Exception:
            continue
        out.append(r)
    return out


def load_events(path: Path) -> tuple[list, list, list]:
    """Same pairing as hero_heldout.py."""
    ev = list(csv.DictReader(path.open(encoding="utf-8", newline="")))
    op: dict = {}
    heats, unplugs, outages = [], [], []
    for e in ev:
        key = (e["kind"], e["note"])
        if e["start_or_end"] == "start":
            op[key] = (e["zone"], parse_utc(e["utc_time"]))
        else:
            z, a = op.pop(key)
            b = parse_utc(e["utc_time"])
            kind = e["kind"]
            if kind == "dry_heat":
                heats.append((e["note"], z, a, b))
            elif kind == "gateway_stop":
                outages.append((e["note"], z, a, b))
            else:
                unplugs.append((e["note"], z, a, b))
    return heats, unplugs, outages


def build_grid(rx: list[dict]):
    t0 = minute(min(parse_utc(r["utc"]) for r in rx))
    t1 = minute(max(parse_utc(r["utc"]) for r in rx))
    n = int((t1 - t0).total_seconds() // 60) + 1
    grid = [t0 + timedelta(minutes=k) for k in range(n)]
    lane_t = {z: [None] * n for z in ZONES}
    lane_h = {z: [None] * n for z in ZONES}
    lane_seq = {z: [None] * n for z in ZONES}
    acc_t: dict = {}
    acc_h: dict = {}
    acc_seq: dict = {}
    for r in rx:
        z = r["zone_id"]
        if z not in lane_t:
            continue
        k = int((minute(parse_utc(r["utc"])) - t0).total_seconds() // 60)
        if k < 0 or k >= n:
            continue
        acc_t.setdefault((z, k), []).append(float(r["T"]))
        try:
            acc_h.setdefault((z, k), []).append(float(r["RH"]))
        except Exception:
            acc_h.setdefault((z, k), []).append(50.0)
        try:
            acc_seq[(z, k)] = int(float(r.get("seq") or 0))
        except Exception:
            acc_seq[(z, k)] = 0
    for (z, k), v in acc_t.items():
        lane_t[z][k] = st.mean(v)
        lane_h[z][k] = st.mean(acc_h[(z, k)])
        lane_seq[z][k] = acc_seq.get((z, k), 0)
    return t0, t1, n, grid, lane_t, lane_h, lane_seq


def k_of(t0: datetime, t: datetime) -> int:
    return int((minute(t) - t0).total_seconds() // 60)


def run_threshold(lane_t, n, watchdog: bool):
    last = {z: None for z in ZONES}
    silent = {z: 0 for z in ZONES}
    busy = 0
    acts = []
    for k in range(n):
        for z in ZONES:
            if lane_t[z][k] is None:
                silent[z] += 1
            else:
                silent[z] = 0
                last[z] = lane_t[z][k]
        if busy == 0:
            c = [z for z in ZONES if last[z] is not None and last[z] >= LIM]
            if not c and watchdog:
                c = [z for z in ZONES if silent[z] >= WD]
            if c:
                z = max(
                    c,
                    key=lambda zz: (
                        silent[zz]
                        if watchdog and last[zz] is not None and last[zz] < LIM
                        else 0,
                        W[zz],
                    ),
                )
                acts.append((k, z))
                busy = K
        busy = max(0, busy - 1)
    return acts


def run_v2_gateway(algo_root: Path, lane_t, lane_h, lane_seq, n, *, correlated: bool):
    """Full v2 schedule on the 60 s grid. Query succeeds iff the zone has a sample that minute."""
    sys.path.insert(0, str(algo_root))
    try:
        # Fresh import from archived tree (drop any prior belief/bajis).
        for mod in ("bajis", "belief"):
            if mod in sys.modules:
                del sys.modules[mod]
        from bajis import (  # type: ignore
            Action,
            BajisConfig,
            GatewayRuntime,
            ZoneConfig,
            ZoneState,
            correlated_silence_active,
            schedule,
        )
        from belief import ZoneBelief  # type: ignore
    finally:
        pass

    a0 = {1: 0.03, 2: 0.06, 3: 0.08}
    b0 = {1: 0.12, 2: 0.25, 3: 0.3}
    w0 = {1: 1.5, 2: 1.0, 3: 0.7}
    names = {1: "electronics", 2: "paper", 3: "supplies"}
    params = algo_root / "belief_params.json"
    beliefs = {
        z: ZoneBelief.from_params_file(
            z,
            path=str(params),
            a=a0[z],
            b=b0[z],
            learn_online=True,
            learn_baseline=True,
        )
        for z in (1, 2, 3)
    }
    zones = [
        ZoneConfig(z, names[z], w0[z], a=a0[z], b=b0[z]) for z in (1, 2, 3)
    ]
    cfg = BajisConfig(
        c_query=C_QUERY,
        query_fail_act_threshold=N_F,
        inspect_duration_K=K,
        query_retries=2,
    )
    rt = GatewayRuntime()
    fail = {1: 0, 2: 0, 3: 0}
    queried = {1: False, 2: False, 3: False}
    unmet = {1: 0, 2: 0, 3: 0}
    acts: list[tuple[int, str]] = []
    queries: list[tuple[int, str]] = []

    for k in range(n):
        # Ingest reports this minute; silent zones age one step.
        for z in (1, 2, 3):
            zs = str(z)
            if lane_t[zs][k] is not None:
                bel = beliefs[z]
                bel.note_seq_gap(int(lane_seq[zs][k] or 0))
                bel.update(
                    float(lane_t[zs][k]),
                    float(lane_h[zs][k] if lane_h[zs][k] is not None else 50.0),
                    use_rh=True,
                    count_link=False,
                )
                fail[z] = 0
                queried[z] = False
            else:
                beliefs[z].predict(1, count_link=False)

        pre_states = {
            z: ZoneState(
                q=beliefs[z].q,
                delta=beliefs[z].delta,
                unmet=unmet[z],
                q_at_last_obs=beliefs[z].q_at_last_obs,
                query_fail_streak=fail[z],
                queried_since_obs=queried[z],
                p_hat=float(beliefs[z].p_hat),
            )
            for z in (1, 2, 3)
        }
        net_fault = bool(correlated) and correlated_silence_active(pre_states)

        # Resolve any Query issued previous step still pending: on 60 s grid the
        # r=2 / 35 s protocol ends this minute. Success iff a sample existed *this*
        # minute (already applied above). If still marked queried, protocol failed.
        for z in (1, 2, 3):
            if not queried[z]:
                continue
            if lane_t[str(z)][k] is not None:
                fail[z] = 0
                queried[z] = False
            else:
                if net_fault:
                    queried[z] = False  # timeout_fail_correlated: no streak growth
                else:
                    fail[z] += 1
                    queried[z] = False

        # Refresh zone configs with online a,b (gateway does this each step).
        zones_live = [
            ZoneConfig(
                z.zone_id,
                z.name,
                z.weight,
                a=float(beliefs[z.zone_id].a),
                b=float(beliefs[z.zone_id].b),
            )
            for z in zones
        ]
        states = {
            z.zone_id: ZoneState(
                q=beliefs[z.zone_id].q,
                delta=beliefs[z.zone_id].delta,
                unmet=unmet[z.zone_id],
                q_at_last_obs=beliefs[z.zone_id].q_at_last_obs,
                query_fail_streak=fail[z.zone_id],
                queried_since_obs=queried[z.zone_id],
                p_hat=float(beliefs[z.zone_id].p_hat),
            )
            for z in zones_live
        }
        rows = schedule(
            states, zones_live, cfg, rt, correlated_silence=correlated
        )
        for r in rows:
            unmet[r.zone_id] = states[r.zone_id].unmet
            queried[r.zone_id] = states[r.zone_id].queried_since_obs
            if r.action == Action.ACT:
                acts.append((k, str(r.zone_id)))
            elif r.action == Action.QUERY:
                queries.append((k, str(r.zone_id)))
                # On the 60 s grid a full r=2 protocol (≤35 s) finishes inside this step.
                # Succeeds only if the node actually produced a sample this minute.
                if lane_t[str(r.zone_id)][k] is not None:
                    fail[r.zone_id] = 0
                    queried[r.zone_id] = False
                elif net_fault:
                    queried[r.zone_id] = False  # timeout_fail_correlated
                else:
                    fail[r.zone_id] += 1
                    queried[r.zone_id] = False

    # Drop bajis/belief so a second call can re-import cleanly.
    for mod in ("bajis", "belief"):
        if mod in sys.modules:
            del sys.modules[mod]
    if str(algo_root) in sys.path:
        sys.path.remove(str(algo_root))
    return acts, queries


def score_policy(
    name: str,
    acts: list[tuple[int, str]],
    heats,
    unplugs,
    outages,
    t0,
    n,
    lane_t,
    queries: list[tuple[int, str]] | None = None,
    label: str = "",
):
    used = set()
    caught, delays = 0, []
    for note, z, a, b in heats:
        zz = str(z) if not isinstance(z, str) else z
        # hero_heldout uses zone from events as string already
        hot = [
            k
            for k in range(k_of(t0, a), min(n, k_of(t0, b) + 3))
            if lane_t[zz][k] is not None and lane_t[zz][k] >= LIM
        ]
        on = hot[0] if hot else k_of(t0, a)
        hit = [(k, z2) for (k, z2) in acts if z2 == zz and on <= k <= k_of(t0, b) + 2]
        if hit:
            caught += 1
            delays.append(hit[0][0] - on)
            used.update(hit)
    up = []
    for note, z, a, b in unplugs:
        zz = str(z) if not isinstance(z, str) else z
        hit = [
            (k, z2)
            for (k, z2) in acts
            if z2 == zz and k_of(t0, a) <= k <= k_of(t0, b) + 2
        ]
        up.append(f"{(hit[0][0] - k_of(t0, a))} min" if hit else "none")
        used.update(hit)
    out_acts = sum(
        1
        for (k, z2) in acts
        for (_, _, a, b) in outages
        if k_of(t0, a) <= k <= k_of(t0, b)
    )
    used.update(
        (k, z2)
        for (k, z2) in acts
        for (_, _, a, b) in outages
        if k_of(t0, a) <= k <= k_of(t0, b)
    )
    other = [x for x in acts if x not in used]
    hours = n / 60.0
    qph = ""
    if queries is not None:
        qph = round(len(queries) / hours, 1)
    row = {
        "label": label,
        "policy": name,
        "heat_caught": f"{caught}/{len(heats)}",
        "median_delay_min": (st.median(delays) if delays else ""),
        "unplug_to_act": "; ".join(up),
        "acts_in_outage": out_acts,
        "other_acts": len(other),
        "acts_total": len(acts),
        "acts_per_h": round(len(acts) / hours, 1),
        "queries_per_h": qph,
        "minutes": n,
    }
    return row


def acts_in_window(acts, t0, start, end, *, half_open: bool = False) -> int:
    """Count Acts with minute index in [start, end] (or [start, end) if half_open).

    Counterfactual outages use half_open=True so the minute when traffic resumes
    (end timestamp) is not scored as 'during outage'.
    """
    ks, ke = k_of(t0, start), k_of(t0, end)
    if half_open:
        return sum(1 for (k, _) in acts if ks <= k < ke)
    return sum(1 for (k, _) in acts if ks <= k <= ke)


def main() -> None:
    session = ROOT / "data" / "DHT_heldout1_pi"
    src = session / "from_pi_final" if (session / "from_pi_final" / "rx_log.csv").is_file() else session / "from_pi"
    src_tag = src.name
    print(f"DEVELOPMENT: data source={src} (seen before v2 was designed)")

    tmp = Path(tempfile.mkdtemp(prefix="heldout_v2_"))
    try:
        export_heldout_v2(tmp)
        algo = tmp / "algorithm"

        rx = load_rx(src / "rx_log.csv")
        heats, unplugs, outages = load_events(src / "events.csv")
        # Override outage end to the labelled 21:38–21:47Z window from events.
        # (hero uses events as-is; we keep them.)
        t0, t1, n, grid, lane_t, lane_h, lane_seq = build_grid(rx)

        # Live base decisions (Pi ran add36d3 — label base, never v1).
        dec = list(csv.DictReader((src / "decisions.csv").open(encoding="utf-8")))
        live = [
            (k_of(t0, parse_utc(d["utc"])), d["zone_id"])
            for d in dec
            if d["action"] == "act"
        ]
        live_q = [
            (k_of(t0, parse_utc(d["utc"])), d["zone_id"])
            for d in dec
            if d["action"] == "query"
        ]

        thr = run_threshold(lane_t, n, False)
        thr_wd = run_threshold(lane_t, n, True)
        v2_acts, v2_q = run_v2_gateway(
            algo, lane_t, lane_h, lane_seq, n, correlated=True
        )

        label = (
            f"DEVELOPMENT: {src_tag}; data seen before v2; "
            f"code=tag {TAG}; not a held-out claim"
        )
        rows = [
            score_policy(
                "Threshold", thr, heats, unplugs, outages, t0, n, lane_t, label=label
            ),
            score_policy(
                "Threshold + watchdog",
                thr_wd,
                heats,
                unplugs,
                outages,
                t0,
                n,
                lane_t,
                label=label,
            ),
            score_policy(
                "BAJIS base (live)",
                live,
                heats,
                unplugs,
                outages,
                t0,
                n,
                lane_t,
                queries=live_q,
                label=label,
            ),
            score_policy(
                "BAJIS v2.1 (replay DEVELOPMENT)",
                v2_acts,
                heats,
                unplugs,
                outages,
                t0,
                n,
                lane_t,
                queries=v2_q,
                label=label,
            ),
        ]

        out_hero = ROOT / "figures" / "hero_heldout1_v2_dev.csv"
        out_hero.parent.mkdir(parents=True, exist_ok=True)
        with out_hero.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        print("\n=== hero_heldout1_v2_dev.csv ===")
        for r in rows:
            print(r)
        print("wrote", out_hero)
        print("grid", t0.isoformat(), "->", t1.isoformat(), "minutes", n)

        # --- 15-min AP-off counterfactual: drop all zone rows 21:38–21:53Z in a copy ---
        # Drop [21:38, 21:53) → 15 minutes of all-zone silence; raw file untouched.
        rx_cf = []
        for r in rx:
            t = parse_utc(r["utc"])
            if AP_START <= t < AP_END_CF15:
                continue
            rx_cf.append(r)
        # Keep same outer grid as original session for comparable minute indices.
        # Rebuild lanes on original t0/n but with CF rx (silence filled in outage).
        lane_t_cf = {z: [None] * n for z in ZONES}
        lane_h_cf = {z: [None] * n for z in ZONES}
        lane_seq_cf = {z: [None] * n for z in ZONES}
        acc_t: dict = {}
        acc_h: dict = {}
        acc_seq: dict = {}
        for r in rx_cf:
            z = r["zone_id"]
            if z not in lane_t_cf:
                continue
            k = int((minute(parse_utc(r["utc"])) - t0).total_seconds() // 60)
            if k < 0 or k >= n:
                continue
            acc_t.setdefault((z, k), []).append(float(r["T"]))
            try:
                acc_h.setdefault((z, k), []).append(float(r["RH"]))
            except Exception:
                acc_h.setdefault((z, k), []).append(50.0)
            try:
                acc_seq[(z, k)] = int(float(r.get("seq") or 0))
            except Exception:
                acc_seq[(z, k)] = 0
        for (z, k), v in acc_t.items():
            lane_t_cf[z][k] = st.mean(v)
            lane_h_cf[z][k] = st.mean(acc_h[(z, k)])
            lane_seq_cf[z][k] = acc_seq.get((z, k), 0)

        thr_cf = run_threshold(lane_t_cf, n, False)
        thr_wd_cf = run_threshold(lane_t_cf, n, True)
        v2_cf, _ = run_v2_gateway(
            algo, lane_t_cf, lane_h_cf, lane_seq_cf, n, correlated=True
        )
        # Base gateway = no network-fault rule → replay v2 schedule with correlated_silence=False
        # (same Wait/Query/Act + learning stack would still escalate; base on Pi had no learning
        # either, but the counterfactual asks what Acts during outage each *policy* produces.
        # "base" here = escalate on failed queries / silence without correlated-silence suppress.)
        base_cf, _ = run_v2_gateway(
            algo, lane_t_cf, lane_h_cf, lane_seq_cf, n, correlated=False
        )

        cf_lab = (
            "DEVELOPMENT counterfactual: AP-off extended 21:38-21:53Z "
            "(rows dropped in copy only; score half-open [start,end))"
        )
        cf_rows = [
            {
                "label": cf_lab,
                "policy": "base (no network-fault rule)",
                "outage_window": "21:38-21:53Z",
                "acts_during_outage": acts_in_window(
                    base_cf, t0, AP_START, AP_END_CF15, half_open=True
                ),
            },
            {
                "label": cf_lab,
                "policy": "v2 (correlated-silence / network-fault rule)",
                "outage_window": "21:38-21:53Z",
                "acts_during_outage": acts_in_window(
                    v2_cf, t0, AP_START, AP_END_CF15, half_open=True
                ),
            },
            {
                "label": cf_lab,
                "policy": "Threshold",
                "outage_window": "21:38-21:53Z",
                "acts_during_outage": acts_in_window(
                    thr_cf, t0, AP_START, AP_END_CF15, half_open=True
                ),
            },
            {
                "label": cf_lab,
                "policy": "Threshold + watchdog",
                "outage_window": "21:38-21:53Z",
                "acts_during_outage": acts_in_window(
                    thr_wd_cf, t0, AP_START, AP_END_CF15, half_open=True
                ),
            },
        ]
        out_cf = ROOT / "figures" / "outage15_counterfactual.csv"
        with out_cf.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(cf_rows[0].keys()))
            w.writeheader()
            w.writerows(cf_rows)
        print("\n=== outage15_counterfactual.csv ===")
        for r in cf_rows:
            print(r)
        print("wrote", out_cf)
        print(
            "NOTE: raw data/*/rx_log.csv untouched; CF used an in-memory filtered copy."
        )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
