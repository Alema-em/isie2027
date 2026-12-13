"""Held-out TIMER-driven replay of frozen heldout-v2.1 (and base) on DHT_heldout2.

Finding: live server.py only steps inside _maybe_step() on packet ingest / API;
there is no timer. During Wi-Fi AP-off, decisions.csv has a multi-minute gap, so
"0 Acts during outage" on the live log is NOT evidence for the network-fault rule.

This script exports tag code as LF blobs (Windows git archive is CRLF-unsafe),
replays data/DHT_heldout2/from_pi on a 60 s grid with one decision every minute
whether or not packets arrive, and scores with scripts/figs/hero_heldout.py
scenario definitions.

Label: "held-out replay, timer-driven" — v2.1 was tagged before DHT_heldout2.

Outputs (local / untracked figures/):
  figures/hero_heldout2_v21_replay.csv
  figures/hero_heldout2_v21_replay_acts.csv

Usage:
  python scripts/figs/replay_heldout2_timer.py
"""

from __future__ import annotations

import csv
import hashlib
import io
import statistics as st
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TAG_V21 = "heldout-v2.1"
TAG_BASE = "add36d3"
C_QUERY = 0.05
N_F = 2
K = 3
LIM = 30.0
WD = 2
W = {"1": 1.5, "2": 1.0, "3": 0.7}
ZONES = ["1", "2", "3"]
A0 = {1: 0.03, 2: 0.06, 3: 0.08}
B0 = {1: 0.12, 2: 0.25, 3: 0.3}
W0 = {1: 1.5, 2: 1.0, 3: 0.7}
NAMES = {1: "electronics", 2: "paper", 3: "supplies"}


def parse_utc(s: str) -> datetime:
    return datetime.fromisoformat(s.strip().replace("Z", "+00:00"))


def minute(t: datetime) -> datetime:
    return t.replace(second=0, microsecond=0)


def md5_prefix(data: bytes, n: int = 12) -> str:
    return hashlib.md5(data).hexdigest()[:n]


def export_ref(ref: str, dest: Path) -> dict[str, str]:
    """Export algorithm/ (+ belief_params if present) as LF blobs for ref."""
    names = subprocess.check_output(
        ["git", "ls-tree", "-r", "--name-only", ref, "algorithm"],
        cwd=ROOT,
        text=True,
    ).splitlines()
    # Prefer algorithm only for replay imports; dashboard not required.
    dest.mkdir(parents=True, exist_ok=True)
    tar_path = dest.with_suffix(".tar")
    with tarfile.open(tar_path, "w") as tar:
        for rel in names:
            data = subprocess.check_output(["git", "show", f"{ref}:{rel}"], cwd=ROOT)
            info = tarfile.TarInfo(name=rel)
            info.size = len(data)
            info.mode = 0o644
            tar.addfile(info, io.BytesIO(data))
    with tarfile.open(tar_path, "r") as tar:
        tar.extractall(dest)
    prefixes = {}
    for rel in ("algorithm/belief.py", "algorithm/bajis.py"):
        blob = subprocess.check_output(["git", "show", f"{ref}:{rel}"], cwd=ROOT)
        prefixes[rel] = md5_prefix(blob)
        print(f"md5 {prefixes[rel]}  {ref}:{rel}")
    return prefixes


def load_rx_ok(path: Path) -> list[dict]:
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


def load_drop_mask(path: Path, t0: datetime, n: int) -> set[tuple[str, int]]:
    """(zone, minute_index) that saw cause=dropped — documents the live loss mask."""
    raw = path.read_bytes().replace(b"\x00", b"")
    rows = list(csv.DictReader(raw.decode("utf-8", errors="replace").splitlines()))
    mask: set[tuple[str, int]] = set()
    for r in rows:
        if (r.get("cause") or "").strip() != "dropped":
            continue
        z = r.get("zone_id") or ""
        if z not in ZONES:
            continue
        k = int((minute(parse_utc(r["utc"])) - t0).total_seconds() // 60)
        if 0 <= k < n:
            mask.add((z, k))
    return mask


def load_events(path: Path):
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
            elif kind in ("heat_unplug", "node_unplug"):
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


def clear_algo_modules(algo_root: Path | None = None) -> None:
    for mod in ("bajis", "belief"):
        if mod in sys.modules:
            del sys.modules[mod]
    if algo_root is not None:
        s = str(algo_root)
        while s in sys.path:
            sys.path.remove(s)


def run_threshold(lane_t, n, watchdog: bool):
    last = {z: None for z in ZONES}
    silent = {z: 0 for z in ZONES}
    busy = 0
    acts = []
    details = []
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
                reason = (
                    "watchdog"
                    if watchdog and (last[z] is None or last[z] < LIM)
                    else "threshold"
                )
                acts.append((k, z))
                details.append(
                    {
                        "k": k,
                        "zone": z,
                        "q": "",
                        "delta": silent[z],
                        "reason": reason,
                    }
                )
                busy = K
        busy = max(0, busy - 1)
    return acts, details


def run_gateway(
    algo_root: Path,
    *,
    mode: str,
    lane_t,
    lane_h,
    lane_seq,
    n,
):
    """Timer-driven BAJIS on the 60 s grid.

    mode='v21': heldout-v2.1 (online learning + correlated silence + note_seq_gap).
    mode='base': add36d3 (no online baseline / no network-fault rule).
    Query succeeds iff the zone has an ingested (read_ok=1) sample that minute —
    the live drop mask is already applied by building lanes from OK rows only.
    """
    clear_algo_modules()
    sys.path.insert(0, str(algo_root))
    try:
        from bajis import (  # type: ignore
            Action,
            BajisConfig,
            GatewayRuntime,
            ZoneConfig,
            ZoneState,
            schedule,
        )
        from belief import ZoneBelief  # type: ignore

        correlated = False
        correlated_silence_active = None
        if mode == "v21":
            from bajis import correlated_silence_active as csa  # type: ignore

            correlated_silence_active = csa
            correlated = True

        if mode == "v21":
            params = algo_root / "belief_params.json"
            if not params.is_file():
                raise SystemExit(f"STOP: missing {params}")
            beliefs = {
                z: ZoneBelief.from_params_file(
                    z,
                    path=str(params),
                    a=A0[z],
                    b=B0[z],
                    learn_online=True,
                    learn_baseline=True,
                )
                for z in (1, 2, 3)
            }
        else:
            beliefs = {
                z: ZoneBelief(zone_id=z, a=A0[z], b=B0[z]) for z in (1, 2, 3)
            }

        zones = [
            ZoneConfig(z, NAMES[z], W0[z], a=A0[z], b=B0[z]) for z in (1, 2, 3)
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
        details: list[dict] = []

        for k in range(n):
            for z in (1, 2, 3):
                zs = str(z)
                if lane_t[zs][k] is not None:
                    bel = beliefs[z]
                    if mode == "v21":
                        bel.note_seq_gap(int(lane_seq[zs][k] or 0))
                        bel.update(
                            float(lane_t[zs][k]),
                            float(lane_h[zs][k] if lane_h[zs][k] is not None else 50.0),
                            use_rh=True,
                            count_link=False,
                        )
                    else:
                        bel.update(
                            float(lane_t[zs][k]),
                            float(lane_h[zs][k] if lane_h[zs][k] is not None else 50.0),
                            use_rh=True,
                        )
                    fail[z] = 0
                    queried[z] = False
                else:
                    if mode == "v21":
                        beliefs[z].predict(1, count_link=False)
                    else:
                        beliefs[z].predict(1)

            if mode == "v21":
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
                net_fault = bool(correlated_silence_active(pre_states))
            else:
                net_fault = False

            for z in (1, 2, 3):
                if not queried[z]:
                    continue
                if lane_t[str(z)][k] is not None:
                    fail[z] = 0
                    queried[z] = False
                else:
                    if net_fault:
                        queried[z] = False
                    else:
                        fail[z] += 1
                        queried[z] = False

            if mode == "v21":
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
                    states, zones_live, cfg, rt, correlated_silence=True
                )
            else:
                zones_live = zones
                states = {
                    z.zone_id: ZoneState(
                        q=beliefs[z.zone_id].q,
                        delta=beliefs[z.zone_id].delta,
                        unmet=unmet[z.zone_id],
                        q_at_last_obs=beliefs[z.zone_id].q_at_last_obs,
                        query_fail_streak=fail[z.zone_id],
                        queried_since_obs=queried[z.zone_id],
                        p_hat=0.05,
                    )
                    for z in zones_live
                }
                rows = schedule(states, zones_live, cfg, rt)

            for r in rows:
                unmet[r.zone_id] = states[r.zone_id].unmet
                queried[r.zone_id] = states[r.zone_id].queried_since_obs
                if r.action == Action.ACT:
                    acts.append((k, str(r.zone_id)))
                    details.append(
                        {
                            "k": k,
                            "zone": str(r.zone_id),
                            "q": round(float(r.q), 4),
                            "delta": int(r.delta),
                            "reason": r.act_reason or "",
                        }
                    )
                elif r.action == Action.QUERY:
                    queries.append((k, str(r.zone_id)))
                    if lane_t[str(r.zone_id)][k] is not None:
                        fail[r.zone_id] = 0
                        queried[r.zone_id] = False
                    elif net_fault:
                        queried[r.zone_id] = False
                    else:
                        fail[r.zone_id] += 1
                        queried[r.zone_id] = False
    finally:
        clear_algo_modules(algo_root)

    return acts, queries, details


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
        zz = str(z)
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
        zz = str(z)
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
    return {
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


def main() -> None:
    src = ROOT / "data" / "DHT_heldout2" / "from_pi"
    if not (src / "rx_log.csv").is_file():
        raise SystemExit(f"STOP: missing {src / 'rx_log.csv'}")

    print("FINDING check: live decision gaps around AP-off")
    dec = list(csv.DictReader((src / "decisions.csv").open(encoding="utf-8")))
    times = [parse_utc(d["utc"]) for d in dec]
    for i in range(1, len(times)):
        gap_s = (times[i] - times[i - 1]).total_seconds()
        if gap_s > 90:
            print(
                f"  gap {times[i-1].isoformat()} -> {times[i].isoformat()} "
                f"({gap_s/60:.1f} min)"
            )

    rx = load_rx_ok(src / "rx_log.csv")
    heats, unplugs, outages = load_events(src / "events.csv")
    t0, t1, n, grid, lane_t, lane_h, lane_seq = build_grid(rx)
    drop_mask = load_drop_mask(src / "rx_log.csv", t0, n)
    print(
        f"grid {t0.isoformat()} -> {t1.isoformat()} minutes={n} "
        f"heats={len(heats)} unplugs={len(unplugs)} outages={len(outages)} "
        f"drop_mask_cells={len(drop_mask)}"
    )
    for note, z, a, b in outages:
        print(f"  outage {note}: {a.isoformat()} -> {b.isoformat()} zone={z!r}")
    for note, z, a, b in unplugs:
        print(f"  unplug {note}: zone={z} {a.isoformat()} -> {b.isoformat()}")

    live_acts = [
        (k_of(t0, parse_utc(d["utc"])), d["zone_id"])
        for d in dec
        if d["action"] == "act"
    ]
    live_q = [
        (k_of(t0, parse_utc(d["utc"])), d["zone_id"])
        for d in dec
        if d["action"] == "query"
    ]

    tmp = Path(tempfile.mkdtemp(prefix="heldout2_timer_"))
    print(f"\nexport temp={tmp}")
    export_ref(TAG_V21, tmp / "v21")
    export_ref(TAG_BASE, tmp / "base")

    thr, thr_d = run_threshold(lane_t, n, False)
    thr_wd, thr_wd_d = run_threshold(lane_t, n, True)
    v21_acts, v21_q, v21_d = run_gateway(
        tmp / "v21" / "algorithm",
        mode="v21",
        lane_t=lane_t,
        lane_h=lane_h,
        lane_seq=lane_seq,
        n=n,
    )
    base_acts, base_q, base_d = run_gateway(
        tmp / "base" / "algorithm",
        mode="base",
        lane_t=lane_t,
        lane_h=lane_h,
        lane_seq=lane_seq,
        n=n,
    )

    label = (
        "held-out replay, timer-driven; DHT_heldout2/from_pi; "
        f"code={TAG_V21} (tagged before this session); "
        "NOT live packet-driven evidence for network-fault"
    )
    label_base = (
        "held-out replay, timer-driven; DHT_heldout2/from_pi; "
        f"code={TAG_BASE} base gateway; comparison only"
    )
    label_live = (
        "LIVE packet-driven (no timer); AP-off leaves a decisions.csv gap — "
        "network-fault rule was NOT evaluated live during all-zone silence"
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
            "BAJIS base (timer replay)",
            base_acts,
            heats,
            unplugs,
            outages,
            t0,
            n,
            lane_t,
            queries=base_q,
            label=label_base,
        ),
        score_policy(
            "BAJIS v2.1 (held-out timer replay)",
            v21_acts,
            heats,
            unplugs,
            outages,
            t0,
            n,
            lane_t,
            queries=v21_q,
            label=label,
        ),
        score_policy(
            "BAJIS v2.1 live (packet-driven)",
            live_acts,
            heats,
            unplugs,
            outages,
            t0,
            n,
            lane_t,
            queries=live_q,
            label=label_live,
        ),
    ]

    out_hero = ROOT / "figures" / "hero_heldout2_v21_replay.csv"
    out_acts = ROOT / "figures" / "hero_heldout2_v21_replay_acts.csv"
    out_hero.parent.mkdir(parents=True, exist_ok=True)
    with out_hero.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    pol_acts = {
        "Threshold": thr,
        "Threshold + watchdog": thr_wd,
        "BAJIS base (timer replay)": base_acts,
        "BAJIS v2.1 (held-out timer replay)": v21_acts,
        "BAJIS v2.1 live (packet-driven)": live_acts,
    }
    with out_acts.open("w", encoding="utf-8", newline="") as f:
        ww = csv.writer(f)
        ww.writerow(["policy", "utc_minute", "zone"])
        for name, acts in pol_acts.items():
            for k, z in acts:
                ww.writerow([name, grid[k].strftime("%Y-%m-%dT%H:%M"), z])

    print("\n=== hero_heldout2_v21_replay.csv ===")
    for r in rows:
        print(r)
    print("wrote", out_hero)
    print("wrote", out_acts)

    # Acts inside AP-off with reasons (v2.1 timer + base timer).
    print("\n=== Acts inside AP-off window (timer replays) ===")
    for name, details in (
        ("BAJIS v2.1 (held-out timer replay)", v21_d),
        ("BAJIS base (timer replay)", base_d),
        ("Threshold", thr_d),
        ("Threshold + watchdog", thr_wd_d),
    ):
        print(f"-- {name}")
        any_row = False
        for (_, _, a, b) in outages:
            ks, ke = k_of(t0, a), k_of(t0, b)
            for d in details:
                if ks <= d["k"] <= ke:
                    any_row = True
                    utc = grid[d["k"]].strftime("%Y-%m-%dT%H:%M")
                    print(
                        f"  {utc}Z zone={d['zone']} q={d['q']} "
                        f"delta={d['delta']} reason={d['reason']!r}"
                    )
        if not any_row:
            print("  (none)")

    print("\nSTOP — Task 1 done. Await Alema/Claude before Task 2.")


if __name__ == "__main__":
    main()
