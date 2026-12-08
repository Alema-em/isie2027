"""Raspberry Pi shadow gateway — Wait / Query / Act with live Query protocol."""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import threading
import time
import traceback
from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Deque, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "algorithm"))

from bajis import Action, BajisConfig, GatewayRuntime, ZoneConfig, ZoneState, schedule  # noqa: E402
from belief import ZoneBelief  # noqa: E402


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class Sample:
    T: float
    RH: float
    seq: int
    ts_ms: int
    read_ok: int
    boot_id: int
    rx_ts: float
    cause: str = "periodic"
    qid: int = 0


@dataclass
class PendingQuery:
    qid: int
    zone_id: int
    attempts: int
    t_sent: float
    max_attempts: int


@dataclass
class Gateway:
    zones: Dict[int, ZoneConfig]
    beliefs: Dict[int, ZoneBelief]
    unmet: Dict[int, int] = field(default_factory=dict)
    window: Dict[int, Deque[Sample]] = field(default_factory=dict)
    last_seq: Dict[int, int] = field(default_factory=dict)
    last_boot: Dict[int, int] = field(default_factory=dict)
    seq_gaps: Dict[int, int] = field(default_factory=dict)
    seq_steps: Dict[int, int] = field(default_factory=dict)
    query_fail_streak: Dict[int, int] = field(default_factory=dict)
    rh_sat: Dict[int, int] = field(default_factory=dict)
    queried_since_obs: Dict[int, bool] = field(default_factory=dict)
    pending: Dict[int, PendingQuery] = field(default_factory=dict)
    runtime: GatewayRuntime = field(default_factory=GatewayRuntime)
    cfg: BajisConfig = field(default_factory=BajisConfig)
    lock: threading.Lock = field(default_factory=threading.Lock)
    step: int = 0
    shadow: bool = True
    run_id: str = ""
    qid_seq: int = 0

    def __post_init__(self) -> None:
        for zid in self.zones:
            self.unmet.setdefault(zid, 0)
            self.window.setdefault(zid, deque())
            self.seq_gaps.setdefault(zid, 0)
            self.seq_steps.setdefault(zid, 0)
            self.query_fail_streak.setdefault(zid, 0)
            self.rh_sat.setdefault(zid, 0)
            self.queried_since_obs.setdefault(zid, False)

    def _p_hat(self, zid: int) -> float:
        steps = max(1, self.seq_steps[zid])
        return max(self.cfg.p_hat_floor, min(1.0, self.seq_gaps[zid] / steps))

    def on_telemetry(self, payload: dict) -> Sample:
        zid = int(payload["zone_id"])
        if zid not in self.zones:
            raise KeyError(f"unknown zone {zid}")
        sample = Sample(
            T=float(payload.get("T", -999)),
            RH=float(payload.get("RH", -999)),
            seq=int(payload.get("seq", -1)),
            ts_ms=int(payload.get("ts_ms", 0)),
            read_ok=int(payload.get("read_ok", 1)),
            boot_id=int(payload.get("boot_id", 0)),
            rx_ts=time.time(),
            cause=str(payload.get("cause", "periodic")),
            qid=int(payload.get("qid", 0) or 0),
        )
        with self.lock:
            prev = self.last_seq.get(zid)
            if prev is not None and sample.seq >= 0 and prev >= 0:
                gap = sample.seq - prev - 1
                self.seq_steps[zid] += 1
                if gap > 0:
                    self.seq_gaps[zid] += gap
            self.last_boot[zid] = sample.boot_id
            self.last_seq[zid] = sample.seq
            self.window[zid].append(sample)

            # Query reply matching
            pend = self.pending.get(zid)
            if (
                pend is not None
                and sample.cause == "query"
                and sample.qid == pend.qid
                and sample.read_ok == 1
            ):
                del self.pending[zid]
                self.queried_since_obs[zid] = False
                self.query_fail_streak[zid] = 0

            if sample.read_ok == 1 and sample.T > -100:
                self.queried_since_obs[zid] = False
        return sample

    def _window_mean(self, samples: List[Sample]) -> Tuple[Optional[Tuple[float, float]], int, int]:
        ok = [s for s in samples if s.read_ok == 1 and s.T > -100 and s.RH > -100]
        n_fail = len(samples) - len(ok)
        if not ok:
            return None, 0, n_fail
        return (sum(s.T for s in ok) / len(ok), sum(s.RH for s in ok) / len(ok)), len(ok), n_fail

    def decision_step(self) -> list[dict]:
        t0 = time.perf_counter()
        with self.lock:
            states: Dict[int, ZoneState] = {}
            inputs: Dict[int, dict] = {}
            for zid, bel in self.beliefs.items():
                samples = list(self.window[zid])
                self.window[zid].clear()
                mean, n_valid, n_fail = self._window_mean(samples)
                if mean is not None:
                    mean_T, mean_RH = mean
                    if mean_RH >= 99.5:
                        self.rh_sat[zid] = self.rh_sat.get(zid, 0) + 1
                    else:
                        self.rh_sat[zid] = 0
                    use_rh = self.rh_sat[zid] < 2
                    bel.update(mean_T, mean_RH, use_rh=use_rh)
                    tag = "" if use_rh else "_rh_saturated"
                    ingest = f"update_n={n_valid}_fail={n_fail}{tag}"
                else:
                    self.rh_sat[zid] = 0
                    bel.predict(1)
                    ingest = f"miss_fail={n_fail}_n={len(samples)}"
                    mean_T, mean_RH = "", ""
                inputs[zid] = {
                    "ingest": ingest,
                    "mean_T": mean_T if mean_T == "" else round(float(mean_T), 4),
                    "mean_RH": mean_RH if mean_RH == "" else round(float(mean_RH), 4),
                    "n_valid": n_valid,
                    "n_fail": n_fail,
                }
                states[zid] = ZoneState(
                    q=bel.q,
                    delta=bel.delta,
                    unmet=self.unmet[zid],
                    q_at_last_obs=bel.q_at_last_obs,
                    query_fail_streak=self.query_fail_streak[zid],
                    queried_since_obs=self.queried_since_obs[zid],
                    p_hat=self._p_hat(zid),
                )

            rows = schedule(states, list(self.zones.values()), self.cfg, self.runtime)
            for r in rows:
                self.unmet[r.zone_id] = states[r.zone_id].unmet
                self.queried_since_obs[r.zone_id] = states[r.zone_id].queried_since_obs

            self.step += 1
            latency_us = int((time.perf_counter() - t0) * 1e6)
            out = []
            for r in rows:
                inp = inputs[r.zone_id]
                out.append(
                    {
                        "run_id": self.run_id,
                        "step": self.step,
                        "utc": utc_now(),
                        "zone_id": r.zone_id,
                        "q": round(self.beliefs[r.zone_id].q, 6),
                        "delta": self.beliefs[r.zone_id].delta,
                        "q_at_last_obs": round(self.beliefs[r.zone_id].q_at_last_obs, 6),
                        "mean_T": inp["mean_T"],
                        "mean_RH": inp["mean_RH"],
                        "n_valid": inp["n_valid"],
                        "n_fail": inp["n_fail"],
                        "G": round(r.G, 4),
                        "evi": round(r.evi, 4),
                        "action": r.action.value,
                        "would_act": 1 if r.action == Action.ACT else 0,
                        "would_query": 1 if r.action == Action.QUERY else 0,
                        "act_reason": r.act_reason,
                        "L_act": round(r.L_act, 4),
                        "L_wait": round(r.L_wait, 4),
                        "L_query": round(r.L_query, 4),
                        "shadow": 1 if self.shadow else 0,
                        "ingest": inp["ingest"],
                        "latency_us": latency_us,
                        "multi_eligible_so_far": self.runtime.steps_with_multi_eligible,
                        "steps_total": self.runtime.steps_total,
                        "busy_zone": self.runtime.busy_zone,
                        "K": self.cfg.inspect_duration_K,
                        "queries_so_far": self.runtime.queries_issued,
                        "acts_so_far": self.runtime.acts_issued,
                        "p_hat": round(self._p_hat(r.zone_id), 4),
                        "query_fail_streak": self.query_fail_streak[r.zone_id],
                    }
                )
            return out

    def begin_query(self, zone_id: int) -> PendingQuery:
        with self.lock:
            self.qid_seq += 1
            pq = PendingQuery(
                qid=self.qid_seq,
                zone_id=zone_id,
                attempts=1,
                t_sent=time.time(),
                max_attempts=self.cfg.query_retries + 1,
            )
            self.pending[zone_id] = pq
            self.queried_since_obs[zone_id] = True
            return pq

    def tick_pending(self) -> List[dict]:
        """Return query log events for retries / failures. Caller publishes retries."""
        now = time.time()
        events: List[dict] = []
        with self.lock:
            done_fail = []
            for zid, pend in list(self.pending.items()):
                if now - pend.t_sent < self.cfg.query_timeout_s:
                    continue
                if pend.attempts < pend.max_attempts:
                    pend.attempts += 1
                    pend.t_sent = now
                    events.append(
                        {
                            "qid": pend.qid,
                            "zone_id": zid,
                            "attempt": pend.attempts,
                            "t_sent": utc_now(),
                            "t_reply": "",
                            "outcome": "retry",
                        }
                    )
                else:
                    self.query_fail_streak[zid] = self.query_fail_streak.get(zid, 0) + 1
                    # Allow another Query protocol next step until fail streak hits threshold
                    self.queried_since_obs[zid] = False
                    events.append(
                        {
                            "qid": pend.qid,
                            "zone_id": zid,
                            "attempt": pend.attempts,
                            "t_sent": utc_now(),
                            "t_reply": "",
                            "outcome": "timeout_fail",
                        }
                    )
                    done_fail.append(zid)
            for zid in done_fail:
                del self.pending[zid]
        return events


def default_zones(n: int = 3) -> Dict[int, ZoneConfig]:
    base = [
        ZoneConfig(1, "electronics", 1.5, a=0.03, b=0.12, delta_max=6),
        ZoneConfig(2, "paper", 1.0, a=0.06, b=0.25, delta_max=8),
        ZoneConfig(3, "supplies", 0.7, a=0.08, b=0.30, delta_max=10),
    ]
    return {z.zone_id: z for z in base[: max(1, n)]}


DECISION_FIELDS = [
    "run_id", "step", "utc", "zone_id", "q", "delta", "q_at_last_obs",
    "mean_T", "mean_RH", "n_valid", "n_fail",
    "G", "evi", "action", "would_act", "would_query", "act_reason",
    "L_act", "L_wait", "L_query",
    "shadow", "ingest", "latency_us",
    "multi_eligible_so_far", "steps_total", "busy_zone", "K",
    "queries_so_far", "acts_so_far", "p_hat", "query_fail_streak",
]
RX_FIELDS = [
    "run_id", "rx_utc", "rx_ts", "zone_id", "boot_id", "seq", "ts_ms",
    "read_ok", "T", "RH", "cause", "qid",
]
QUERY_FIELDS = ["qid", "zone_id", "attempt", "t_sent", "t_reply", "outcome"]


def open_csv(path: Path, fields: list[str]):
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    f = path.open("a", newline="", encoding="utf-8")
    w = csv.DictWriter(f, fieldnames=fields)
    if new:
        w.writeheader()
    return f, w


def session_dir(name: str) -> Path:
    d = ROOT / "data" / name
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_rx(wr, s: Sample, zone_id: int, run_id: str) -> None:
    wr.writerow(
        {
            "run_id": run_id,
            "rx_utc": utc_now(),
            "rx_ts": f"{s.rx_ts:.3f}",
            "zone_id": zone_id,
            "boot_id": s.boot_id,
            "seq": s.seq,
            "ts_ms": s.ts_ms,
            "read_ok": s.read_ok,
            "T": s.T,
            "RH": s.RH,
            "cause": s.cause,
            "qid": s.qid,
        }
    )


def selftest_failed_read() -> None:
    zones = default_zones(1)
    bel = ZoneBelief(zone_id=1, a=0.05, b=0.2, q=0.77)
    bel.q_at_last_obs = 0.77
    bel.delta = 2
    gw = Gateway(zones=zones, beliefs={1: bel}, cfg=BajisConfig(inspect_duration_K=1), run_id="selftest")
    q0, d0 = bel.q, bel.delta
    q_pred = 0.05 * (1.0 - q0) + (1.0 - 0.2) * q0
    gw.on_telemetry(
        {"zone_id": 1, "seq": 1, "T": -999, "RH": -999, "ts_ms": 0, "read_ok": 0, "boot_id": 1}
    )
    rows = gw.decision_step()
    assert rows[0]["ingest"].startswith("miss"), rows[0]
    assert abs(gw.beliefs[1].q - q_pred) < 1e-9, (gw.beliefs[1].q, q_pred)
    assert gw.beliefs[1].delta == d0 + 1
    assert rows[0]["n_fail"] >= 1
    print("SELFTEST OK: failed read => miss/predict, delta+1, inputs logged")


def run_dry(period: float, steps: int, sess: Path, K: int, run_id: str) -> None:
    import random

    selftest_failed_read()
    zones = default_zones(3)
    beliefs = {i: ZoneBelief(zone_id=i, a=z.a, b=z.b) for i, z in zones.items()}
    gw = Gateway(
        zones=zones,
        beliefs=beliefs,
        cfg=BajisConfig(inspect_duration_K=K),
        shadow=True,
        run_id=run_id,
    )
    fd, wd = open_csv(sess / "decisions.csv", DECISION_FIELDS)
    fr, wr = open_csv(sess / "rx_log.csv", RX_FIELDS)
    rng = random.Random(0)
    print(f"dry-run session={sess.name} steps={steps} period={period}s K={K} run_id={run_id}")
    try:
        for t in range(steps):
            for zid in zones:
                if 8 <= t < 14 and zid in (2, 3):
                    T, RH = rng.gauss(34.0, 1.0), rng.gauss(74.0, 2.0)
                else:
                    T, RH = rng.gauss(26.0, 0.8), rng.gauss(50.0, 2.0)
                read_ok = 0 if (t == 3 and zid == 1) or rng.random() < 0.03 else 1
                if read_ok == 0:
                    T, RH = -999.0, -999.0
                if rng.random() > 0.15 or (t == 3 and zid == 1):
                    payload = {
                        "zone_id": zid, "seq": t, "T": T, "RH": RH,
                        "ts_ms": t * 5000, "read_ok": read_ok, "boot_id": 1,
                        "cause": "periodic", "qid": 0,
                    }
                    s = gw.on_telemetry(payload)
                    write_rx(wr, s, zid, run_id)
            for row in gw.decision_step():
                wd.writerow(row)
            fd.flush()
            fr.flush()
            time.sleep(period)
    finally:
        fd.close()
        fr.close()
    print(f"wrote {sess / 'rx_log.csv'} and {sess / 'decisions.csv'}")


def run_mqtt(host: str, period: float, sess: Path, K: int, n_zones: int, run_id: str) -> None:
    try:
        import paho.mqtt.client as mqtt
    except ImportError as exc:
        raise SystemExit("pip install paho-mqtt") from exc

    zones = default_zones(n_zones)
    beliefs = {i: ZoneBelief(zone_id=i, a=z.a, b=z.b) for i, z in zones.items()}
    gw = Gateway(
        zones=zones,
        beliefs=beliefs,
        cfg=BajisConfig(inspect_duration_K=K),
        shadow=True,
        run_id=run_id,
    )
    fd, wd = open_csv(sess / "decisions.csv", DECISION_FIELDS)
    fr, wr = open_csv(sess / "rx_log.csv", RX_FIELDS)
    fq, wq = open_csv(sess / "queries.csv", QUERY_FIELDS)
    raw_f = (sess / "rx_raw.jsonl").open("a", encoding="utf-8")
    err_path = sess / "errors.log"
    rx_lock = threading.Lock()

    def on_connect(client, _userdata, _flags, reason_code, _properties=None):
        rc = getattr(reason_code, "value", reason_code)
        if rc == 0:
            client.subscribe("zone/+/telemetry")
            print("subscribed zone/+/telemetry")

    def on_message(_c, _u, msg):
        with rx_lock:
            raw_f.write(
                json.dumps(
                    {
                        "rx_utc": utc_now(),
                        "topic": msg.topic,
                        "payload": msg.payload.decode("utf-8", "replace"),
                    }
                )
                + "\n"
            )
            raw_f.flush()
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
            if payload.get("T") is None or payload.get("RH") is None:
                raise ValueError("null T/RH")
            s = gw.on_telemetry(payload)
        except Exception as exc:
            with err_path.open("a", encoding="utf-8") as ef:
                ef.write(f"{utc_now()} bad_packet {exc} payload={msg.payload!r}\n")
            return
        with rx_lock:
            write_rx(wr, s, int(payload["zone_id"]), run_id)
            fr.flush()
            os.fsync(fr.fileno())
            # log successful query reply
            if s.cause == "query" and s.qid:
                wq.writerow(
                    {
                        "qid": s.qid,
                        "zone_id": int(payload["zone_id"]),
                        "attempt": "",
                        "t_sent": "",
                        "t_reply": utc_now(),
                        "outcome": "ok",
                    }
                )
                fq.flush()

    try:
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    except Exception:
        client = mqtt.Client()
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect_async(host, 1883, 60)
    client.loop_start()
    print(f"mqtt session={sess.name} host={host} period={period}s K={K} run_id={run_id}")
    next_t = time.monotonic() + period
    next_q = time.monotonic() + 1.0
    try:
        while True:
            now = time.monotonic()
            if now >= next_q:
                next_q += 1.0
                for ev in gw.tick_pending():
                    wq.writerow(ev)
                    fq.flush()
                    if ev["outcome"] == "retry":
                        topic = f"zone/{int(ev['zone_id'])}/cmd"
                        payload = json.dumps({"cmd": "query", "qid": int(ev["qid"])})
                        client.publish(topic, payload)
                        print(f"QUERY_RETRY {topic} {payload}", flush=True)
            if now < next_t:
                time.sleep(min(0.2, next_t - now))
                continue
            next_t += period
            try:
                rows = gw.decision_step()
            except Exception:
                with err_path.open("a", encoding="utf-8") as ef:
                    ef.write(f"{utc_now()} step={gw.step}\n{traceback.format_exc()}\n")
                continue
            for row in rows:
                wd.writerow(row)
                print(row, flush=True)
                if int(row.get("would_query", 0)) == 1:
                    pq = gw.begin_query(int(row["zone_id"]))
                    topic = f"zone/{pq.zone_id}/cmd"
                    payload = json.dumps({"cmd": "query", "qid": pq.qid})
                    client.publish(topic, payload)
                    wq.writerow(
                        {
                            "qid": pq.qid,
                            "zone_id": pq.zone_id,
                            "attempt": 1,
                            "t_sent": utc_now(),
                            "t_reply": "",
                            "outcome": "sent",
                        }
                    )
                    fq.flush()
                    print(f"QUERY {topic} {payload}", flush=True)
            fd.flush()
            os.fsync(fd.fileno())
    except KeyboardInterrupt:
        print("stopped")
    finally:
        client.loop_stop()
        fd.close()
        fr.close()
        fq.close()
        raw_f.close()


def main() -> None:
    p = argparse.ArgumentParser(description="ISIE shadow gateway (Wait/Query/Act)")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--mqtt", action="store_true")
    p.add_argument("--selftest", action="store_true")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--period", type=float, default=60.0)
    p.add_argument("--steps", type=int, default=20)
    p.add_argument("--K", type=int, default=3)
    p.add_argument("--zones", type=int, default=3)
    p.add_argument("--session", default="S0_smoke")
    p.add_argument("--resume", action="store_true")
    args = p.parse_args()

    if args.selftest:
        selftest_failed_read()
        return

    sess = session_dir(args.session)
    if (sess / "decisions.csv").exists() and not args.resume:
        sys.exit(
            f"{sess} already has data. Use a new --session name "
            f"(or pass --resume deliberately)."
        )

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    meta = {
        "run_id": run_id,
        "args": vars(args),
        "zones": {str(i): asdict(z) for i, z in default_zones(args.zones).items()},
        "cfg": asdict(BajisConfig(inspect_duration_K=args.K)),
        "note": "EVI Query-before-dispatch; BME280 weekend; DHT11 likelihoods after Monday",
    }
    (sess / f"run_meta_{run_id}.json").write_text(json.dumps(meta, indent=2, default=str), encoding="utf-8")

    if args.dry_run:
        run_dry(args.period, args.steps, sess, args.K, run_id)
    elif args.mqtt:
        run_mqtt(args.host, args.period, sess, args.K, args.zones, run_id)
    else:
        p.error("use --selftest, --dry-run, or --mqtt")


if __name__ == "__main__":
    main()
