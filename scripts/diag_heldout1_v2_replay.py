"""DEVELOPMENT diagnostic: replay DHT_heldout1_pi RX through heldout-v2 belief."""
from __future__ import annotations
import csv, math, sys
from datetime import datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "algorithm"))
from bajis import Action, BajisConfig, GatewayRuntime, ZoneConfig, ZoneState, schedule
from belief import ZoneBelief

def parse_utc(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))

def load(path):
    return list(csv.DictReader(path.open(encoding="utf-8", newline="")))

def main():
    rx_path = ROOT / "figures" / "rx_log_nulstripped.csv"
    if not rx_path.exists():
        raw = (ROOT / "data/DHT_heldout1_pi/from_pi/rx_log.csv").read_bytes()
        rx_path.write_bytes(raw.replace(b"\x00", b""))
    rx = load(rx_path)
    events = load(ROOT / "data/DHT_heldout1_pi/from_pi/events.csv")
    # pair dry_heat
    opens = {}
    heats = []
    for r in events:
        if r["kind"] != "dry_heat":
            continue
        z = int(r["zone"]); note = r["note"]; t = parse_utc(r["utc_time"])
        key = f"{z}:{note}"
        if r["start_or_end"] == "start":
            opens[key] = (z, note, t)
        elif key in opens:
            z0, note0, s = opens.pop(key)
            heats.append((note0, z0, s, t))

    beliefs = {
        z: ZoneBelief.from_params_file(z, a={1:0.03,2:0.06,3:0.08}[z], b={1:0.12,2:0.25,3:0.3}[z],
                                       learn_online=True, learn_baseline=True)
        for z in (1,2,3)
    }
    zones = [
        ZoneConfig(1, "electronics", 1.5, a=0.03, b=0.12),
        ZoneConfig(2, "paper", 1.0, a=0.06, b=0.25),
        ZoneConfig(3, "supplies", 0.7, a=0.08, b=0.3),
    ]
    # minute last sample
    by_min = {}
    for r in rx:
        try:
            z=int(r["zone_id"]); t=parse_utc(r["utc"]); T=float(r["T"]); RH=float(r["RH"]); seq=int(float(r.get("seq") or 0))
        except Exception:
            continue
        by_min[(z, t.strftime("%Y-%m-%dT%H:%M"))] = (T, RH, seq, t)

    ordered = sorted(by_min.items(), key=lambda kv: (kv[0][1], kv[0][0]))
    last_m = {1:None,2:None,3:None}
    # per-minute q after update
    q_at = {}  # (z, minute) -> q
    fail = {1:0,2:0,3:0}
    queried = {1:False,2:False,3:False}
    unmet = {1:0,2:0,3:0}
    rt = GatewayRuntime(); cfg = BajisConfig(inspect_duration_K=3)
    acts = []

    # group minutes
    minutes = sorted({m for (_z,m) in by_min})
    for minute in minutes:
        # ingest any packets this minute
        for z in (1,2,3):
            if (z, minute) in by_min:
                T,RH,seq,t = by_min[(z, minute)]
                bel = beliefs[z]
                if last_m[z] is not None:
                    prev = datetime.fromisoformat(last_m[z]+":00+00:00")
                    cur = datetime.fromisoformat(minute+":00+00:00")
                    gap = int((cur-prev).total_seconds()//60) - 1
                    if gap > 0:
                        bel.predict(gap, count_link=False)
                bel.note_seq_gap(seq)
                bel.update(T, RH, use_rh=True, count_link=False)
                last_m[z] = minute
                fail[z]=0; queried[z]=False
            else:
                # silent minute
                beliefs[z].predict(1, count_link=False)
        states = {
            z.zone_id: ZoneState(
                q=beliefs[z.zone_id].q, delta=beliefs[z.zone_id].delta, unmet=unmet[z.zone_id],
                q_at_last_obs=beliefs[z.zone_id].q_at_last_obs, query_fail_streak=fail[z.zone_id],
                queried_since_obs=queried[z.zone_id], p_hat=beliefs[z.zone_id].p_hat,
            ) for z in zones
        }
        for z in zones:
            q_at[(z.zone_id, minute)] = beliefs[z.zone_id].q
        rows = schedule(states, zones, cfg, rt, correlated_silence=True)
        for r in rows:
            unmet[r.zone_id]=states[r.zone_id].unmet
            queried[r.zone_id]=states[r.zone_id].queried_since_obs
            if r.action == Action.ACT:
                acts.append((minute, r.zone_id, r.act_reason, beliefs[r.zone_id].q))
            if r.action == Action.QUERY:
                queried[r.zone_id]=False
                # assume timeout if no packet next — approximate: if zone silent this minute already handled

    out_rows = []
    for note,z,s,e in heats:
        qs=[]; tmax=None; rhmin=None
        for r in rx:
            try:
                if int(r["zone_id"])!=z: continue
                t=parse_utc(r["utc"])
                if not (s<=t<=e): continue
                T=float(r["T"]); RH=float(r["RH"])
            except Exception:
                continue
            tmax = T if tmax is None else max(tmax,T)
            rhmin = RH if rhmin is None else min(rhmin,RH)
            m=t.strftime("%Y-%m-%dT%H:%M")
            if (z,m) in q_at:
                qs.append(q_at[(z,m)])
        heat_acts=[a for a in acts if a[1]==z and s.strftime("%Y-%m-%dT%H:%M") <= a[0] <= e.strftime("%Y-%m-%dT%H:%M")]
        out_rows.append({
            "label":"DEVELOPMENT_diagnostic_v2",
            "note":note, "zone":z,
            "Tmax": round(tmax,3) if tmax is not None else "",
            "RHmin": round(rhmin,3) if rhmin is not None else "",
            "max_q_v2": round(max(qs),4) if qs else "",
            "n_act_v2": len(heat_acts),
            "act_reasons": "|".join(sorted({a[2] or "" for a in heat_acts})),
            "would_detect": int(bool(qs) and max(qs) >= 0.3),
        })

    out = ROOT/"figures"/"heldout1_v2_diagnostic.csv"
    with out.open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f, fieldnames=list(out_rows[0].keys()))
        w.writeheader(); w.writerows(out_rows)
    print("DEVELOPMENT diagnostic only — not a held-out claim")
    for r in out_rows:
        print(r)
    print("wrote", out)

if __name__ == "__main__":
    main()
