"""Task A: DHT_drop03 live summary + replay with drop mask from the live log.

python algorithm/analyze_drop03.py
Writes figures/drop03_live_vs_replay.csv and prints agreement / disagreements.
"""

from __future__ import annotations

import csv
import math
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from bajis import Action, BajisConfig, GatewayRuntime, ZoneState, schedule
from belief import ZoneBelief
from cq_sweep import K_BUSY
from replay_compare import ROOT, Sample, default_zones, load_rx, subsample_grid

SESSION = ROOT / "data" / "DHT_drop03"
OUT = ROOT / "figures" / "drop03_live_vs_replay.csv"
COMMIT = "f72c123"  # analyze script; update when re-run after fixes


def parse_utc(u: str) -> datetime:
    return datetime.fromisoformat(u.replace("Z", "+00:00"))


def live_summary(rx_path: Path, dec_path: Path, q_path: Path) -> dict:
    rx = list(csv.DictReader(rx_path.open(encoding="utf-8")))
    dec = list(csv.DictReader(dec_path.open(encoding="utf-8"))) if dec_path.exists() else []
    qs = list(csv.DictReader(q_path.open(encoding="utf-8"))) if q_path.exists() else []
    if not rx:
        raise SystemExit(f"empty rx_log: {rx_path}")
    t0 = parse_utc(rx[0]["utc"])
    t1 = parse_utc(rx[-1]["utc"])
    dur_min = (t1 - t0).total_seconds() / 60.0
    by_z = defaultdict(list)
    drops = Counter()
    pkts = Counter()
    query_replies = Counter()
    for r in rx:
        z = int(r["zone_id"])
        pkts[z] += 1
        by_z[z].append(r)
        if r.get("cause") == "dropped":
            drops[z] += 1
        if r.get("cause") == "query" and int(float(r.get("read_ok", 0))) == 1:
            query_replies[z] += 1

    # sequence-gap loss estimate per zone (same rule as live note_seq_gap)
    gap_loss = {}
    for z, rows in by_z.items():
        trials = losses = 0.0
        last = None
        for r in rows:
            if r.get("cause") == "dropped":
                continue
            try:
                seq = int(float(r.get("seq", -1)))
            except ValueError:
                continue
            if seq < 0:
                continue
            if last is not None and seq >= last + 1:
                step = seq - last
                trials += float(step)
                losses += float(max(0, step - 1))
            elif last is None:
                trials += 1.0
            last = seq
        gap_loss[z] = (losses / trials) if trials else float("nan")

    acts = Counter(r["action"] for r in dec)
    q_out = Counter(r.get("outcome", "") for r in qs)
    print("=== LIVE DHT_drop03 ===")
    print(f"utc {rx[0]['utc']} -> {rx[-1]['utc']}  duration_min={dur_min:.1f}")
    print(f"packets_per_zone={dict(pkts)}  dropped_per_zone={dict(drops)}")
    print(f"seq_gap_p_hat≈{ {z: (round(v,4) if v==v else None) for z,v in gap_loss.items()} }")
    print(f"decisions action counts={dict(acts)}  n_dec={len(dec)}")
    print(f"query outcomes={dict(q_out)}  cause=query reply rows per zone={dict(query_replies)}")
    return {
        "rx": rx,
        "dec": dec,
        "qs": qs,
        "dur_min": dur_min,
        "pkts": dict(pkts),
        "drops": dict(drops),
        "gap_loss": gap_loss,
        "acts": dict(acts),
        "q_out": dict(q_out),
        "query_replies": dict(query_replies),
        "t0": t0,
        "t1": t1,
    }


def mask_from_live_grid(
    raw: Dict[int, List[Optional[Sample]]],
    times: List[float],
    rx: List[dict],
) -> Dict[int, List[Optional[Sample]]]:
    """Build masked lanes: None if no non-dropped packet in that minute, else last good sample."""
    t0 = times[0]
    period = 60.0
    n = len(times)
    # bucket non-dropped ok samples; also count drop trials for p̂ (live saw them)
    buckets: Dict[Tuple[int, int], Sample] = {}
    drop_trials: Dict[int, List[Tuple[int, bool]]] = defaultdict(list)  # unused detail
    drops_per_step: Dict[Tuple[int, int], int] = defaultdict(int)
    oks_per_step: Dict[Tuple[int, int], int] = defaultdict(int)
    for r in rx:
        z = int(r["zone_id"])
        ts = parse_utc(r["utc"]).timestamp()
        k = int((ts - t0) // period)
        if k < 0 or k >= n:
            continue
        if r.get("cause") == "dropped":
            drops_per_step[(z, k)] += 1
            continue
        if int(float(r.get("read_ok", 0))) != 1 or float(r["T"]) <= -100:
            continue
        oks_per_step[(z, k)] += 1
        buckets[(z, k)] = (
            float(r["T"]),
            float(r["RH"]),
            1,
            int(float(r.get("seq", -1))),
        )
    lanes: Dict[int, List[Optional[Sample]]] = {}
    for z, lane in raw.items():
        out: List[Optional[Sample]] = []
        for k in range(n):
            # Prefer actual ingested sample; else None (includes drop-only minutes)
            out.append(buckets.get((z, k)))
        lanes[z] = out
    return lanes, drops_per_step, oks_per_step


def replay_bajis(
    lanes: Dict[int, List[Optional[Sample]]],
    raw: Dict[int, List[Optional[Sample]]],
    zones,
    drops_per_step: Optional[Dict[Tuple[int, int], int]] = None,
    oks_per_step: Optional[Dict[Tuple[int, int], int]] = None,
) -> Tuple[dict, List[dict]]:
    """Replay matching live server likelihoods.

    Live ``server.py`` constructs ``ZoneBelief(zone_id, a=..., b=...)`` with the
    *default* Gaussians (mu_t≈26/33), NOT ``belief_params.json``. Using the
    fitted file here made T≈26 °C look like an excursion (tight f0 around 21 °C)
    and spuriously Acted. Match the live code path.

    p̂: each logged ``cause=dropped`` packet is one failed link trial (as live);
    each ingested ok packet is one success trial via note_link_outcome(True).
    """
    beliefs = {
        z.zone_id: ZoneBelief(zone_id=z.zone_id, a=z.a, b=z.b, learn_online=True)
        for z in zones
    }
    unmet = {z.zone_id: 0 for z in zones}
    fail = {z.zone_id: 0 for z in zones}
    queried = {z.zone_id: False for z in zones}
    carry: Dict[int, Optional[Sample]] = {}
    rt = GatewayRuntime()
    cfg = BajisConfig(inspect_duration_K=K_BUSY)
    n_steps = max(len(v) for v in lanes.values())
    n_query = Counter()
    n_act = Counter()
    n_fail_proto = Counter()
    step_log = []
    drops_per_step = drops_per_step or {}
    oks_per_step = oks_per_step or {}

    for s in range(n_steps):
        states = {}
        for z in zones:
            lane = lanes[z.zone_id]
            rep = lane[s] if s < len(lane) else None
            if rep is None and carry.get(z.zone_id) is not None:
                rep = carry.pop(z.zone_id)
            else:
                carry.pop(z.zone_id, None)
            bel = beliefs[z.zone_id]
            # apply this minute's known ingress drops / oks to p̂ (per packet, as live)
            for _ in range(int(drops_per_step.get((z.zone_id, s), 0))):
                bel.note_link_outcome(delivered=False)
            n_ok = int(oks_per_step.get((z.zone_id, s), 0))
            for _ in range(max(0, n_ok)):
                bel.note_link_outcome(delivered=True)
            if rep is None or rep[2] != 1 or rep[0] <= -100:
                bel.predict(1, count_link=False)
            else:
                bel.update(rep[0], rep[1], use_rh=True, count_link=False)
                queried[z.zone_id] = False
                fail[z.zone_id] = 0
            z.a, z.b = bel.a, bel.b
            states[z.zone_id] = ZoneState(
                q=bel.q,
                delta=bel.delta,
                unmet=unmet[z.zone_id],
                q_at_last_obs=bel.q_at_last_obs,
                query_fail_streak=fail[z.zone_id],
                queried_since_obs=queried[z.zone_id],
                p_hat=bel.p_hat,
            )
        for r in schedule(states, zones, cfg, rt):
            unmet[r.zone_id] = states[r.zone_id].unmet
            queried[r.zone_id] = states[r.zone_id].queried_since_obs
            step_log.append(
                {
                    "step": s,
                    "zone_id": r.zone_id,
                    "action": r.action.value,
                    "reason": r.act_reason,
                    "q": r.q,
                    "delta": r.delta,
                    "p_hat": states[r.zone_id].p_hat,
                }
            )
            if r.action == Action.ACT:
                n_act[r.zone_id] += 1
            elif r.action == Action.QUERY:
                n_query[r.zone_id] += 1
                # Live drop mask: success iff a raw (pre-drop) sample exists this minute
                # and the masked lane also has it OR we treat query as needing air path.
                # Match replay_heat: query fails if raw_lane[s] is None.
                raw_lane = raw[r.zone_id]
                if s < len(raw_lane) and raw_lane[s] is not None:
                    # Injected drop minute: if masked is None but raw existed, query
                    # can still succeed on the node (same as server: query never dropped).
                    fail[r.zone_id] = 0
                    queried[r.zone_id] = False
                    carry[r.zone_id] = raw_lane[s]
                else:
                    fail[r.zone_id] += 1
                    queried[r.zone_id] = False
                    n_fail_proto[r.zone_id] += 1

    summary = {
        z.zone_id: {
            "replay_queries": n_query[z.zone_id],
            "replay_acts": n_act[z.zone_id],
            "replay_failed_protocols": n_fail_proto[z.zone_id],
            "replay_p_hat": beliefs[z.zone_id].p_hat,
        }
        for z in zones
    }
    return summary, step_log


def live_per_zone(dec: List[dict], qs: List[dict]) -> dict:
    out = {}
    for z in (1, 2, 3):
        drows = [r for r in dec if int(r["zone_id"]) == z]
        qrows = [r for r in qs if int(r.get("zone", r.get("zone_id", -1))) == z]
        out[z] = {
            "live_queries": sum(1 for r in drows if r["action"] == "query"),
            "live_acts": sum(1 for r in drows if r["action"] == "act"),
            "live_failed_protocols": sum(
                1 for r in qrows if r.get("outcome") == "timeout_fail"
            ),
            # final p̂ not logged live; leave blank / nan
            "live_p_hat": float("nan"),
        }
    return out


def main() -> None:
    rx_path = SESSION / "rx_log.csv"
    if not rx_path.exists():
        raise SystemExit(
            f"MISSING {rx_path}\n"
            "Stop the Pi gateway (Ctrl+C), then from the laptop:\n"
            '  scp -r pi@192.168.22.245:~/isie2027/data/DHT_drop03 '
            '"C:\\Users\\Alema\\OneDrive\\Desktop\\Design Project\\isie2027\\data\\"'
        )

    live = live_summary(rx_path, SESSION / "decisions.csv", SESSION / "queries.csv")
    rows = load_rx(rx_path)
    raw, times = subsample_grid(rows)
    zones = default_zones(sorted(raw))
    lanes, drops_per_step, oks_per_step = mask_from_live_grid(raw, times, live["rx"])
    print(
        f"grid_steps={len(times)} minutes_without_ingested_ok="
        f"{ {z: sum(1 for x in lanes[z] if x is None) for z in lanes} }"
    )
    print(
        "NOTE: nodes send many packets/min; --drop-p 0.3 still left >=1 ingested "
        "sample in almost every minute → live delta stayed 0 → all Wait."
    )

    # For query success: raw should be pre-drop presence. Rebuild raw from all
    # packets including dropped (as Sample) so query can succeed on air.
    raw_incl = {z: [None] * len(times) for z in raw}
    t0 = times[0]
    for r in live["rx"]:
        z = int(r["zone_id"])
        ts = parse_utc(r["utc"]).timestamp()
        k = int((ts - t0) // 60.0)
        if 0 <= k < len(times) and float(r["T"]) > -100:
            raw_incl[z][k] = (
                float(r["T"]),
                float(r["RH"]),
                1,
                int(float(r.get("seq", -1))),
            )

    summary, step_log = replay_bajis(
        lanes, raw_incl, zones, drops_per_step, oks_per_step
    )
    live_z = live_per_zone(live["dec"], live["qs"])
    act_reasons = Counter(
        (x["zone_id"], x["reason"]) for x in step_log if x["action"] == "act"
    )
    print(f"replay Act reasons={dict(act_reasons)}")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    out_rows = []
    print("\n=== LIVE vs REPLAY ===")
    for z in (1, 2, 3):
        L = live_z[z]
        R = summary[z]
        row = {
            "zone_id": z,
            "live_queries": L["live_queries"],
            "replay_queries": R["replay_queries"],
            "live_acts": L["live_acts"],
            "replay_acts": R["replay_acts"],
            "live_failed_protocols": L["live_failed_protocols"],
            "replay_failed_protocols": R["replay_failed_protocols"],
            "live_p_hat": "",
            "replay_p_hat": round(R["replay_p_hat"], 4),
            "seq_gap_p_hat_from_rx": (
                round(live["gap_loss"][z], 4) if z in live["gap_loss"] and live["gap_loss"][z] == live["gap_loss"][z] else ""
            ),
            "dropped_packets": live["drops"].get(z, 0),
            "packets": live["pkts"].get(z, 0),
            "commit": COMMIT,
            "script": "algorithm/analyze_drop03.py",
        }
        out_rows.append(row)
        print(
            f"z{z}: Q live/rep={L['live_queries']}/{R['replay_queries']}  "
            f"A {L['live_acts']}/{R['replay_acts']}  "
            f"FF {L['live_failed_protocols']}/{R['replay_failed_protocols']}  "
            f"p̂_rep={R['replay_p_hat']:.3f}"
        )

    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
        w.writeheader()
        w.writerows(out_rows)
    print(f"wrote {OUT}")

    # Disagreement list: compare per-minute action multisets is hard; report
    # aggregate deltas and note likelihood/timing caveats.
    print("\n=== DISAGREEMENT NOTES (not step-synced clocks) ===")
    print(
        "Live decisions are wall-clock polled; replay is a 60s grid from rx. "
        "Expect count agreement, not identical step indices. "
        "Live uses RH unless saturation; replay here uses use_rh=True on quiet drop session."
    )
    for z in (1, 2, 3):
        L, R = live_z[z], summary[z]
        for key in ("queries", "acts", "failed_protocols"):
            lv, rv = L[f"live_{key}"], R[f"replay_{key}"]
            if lv != rv:
                print(f"  DISAGREE z{z} {key}: live={lv} replay={rv}")


if __name__ == "__main__":
    main()
