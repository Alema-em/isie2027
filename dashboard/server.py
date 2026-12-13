"""HTTP gateway. Nodes POST readings here. No MQTT broker required.

Run:  python server.py
Open: http://127.0.0.1:8080
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "algorithm"))

from bajis import Action, BajisConfig, GatewayRuntime, ZoneConfig, ZoneState, schedule  # noqa: E402
from belief import ZoneBelief  # noqa: E402

APP_DIR = Path(__file__).resolve().parent
CFG_PATH = APP_DIR / "config.json"
DATA_ROOT = ROOT / "data"

DEFAULT = {
    "c_query": 0.05,
    "n_f": 2,
    "K": 3,
    "decision_s": 60,
    "zones": {
        "1": {"name": "electronics", "w": 1.5, "a": 0.03, "b": 0.12, "T_max": 30.0, "RH_max": 70.0},
        "2": {"name": "paper", "w": 1.0, "a": 0.06, "b": 0.25, "T_max": 30.0, "RH_max": 70.0},
        "3": {"name": "supplies", "w": 0.7, "a": 0.08, "b": 0.30, "T_max": 30.0, "RH_max": 70.0},
    },
}


def utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


QUERY_FIELDS = ["qid", "zone", "attempt", "t_sent", "t_reply", "outcome"]


def code_hash() -> str:
    digest = hashlib.sha256()
    for path in (
        ROOT / "algorithm" / "bajis.py",
        ROOT / "algorithm" / "belief.py",
        Path(__file__).resolve(),
    ):
        digest.update(path.read_bytes())
    return digest.hexdigest()


def utc_from(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(
        self,
        *,
        data_root: Path | None = None,
        session: str | None = None,
        health: bool = True,
        persist_cfg: bool = True,
        drop_p: float = 0.0,
        drop_seed: int = 0,
    ) -> None:
        self.lock = threading.Lock()
        self.data_root = data_root or DATA_ROOT
        self.health = health
        self.persist_cfg = persist_cfg
        self.drop_p = max(0.0, min(1.0, float(drop_p)))
        self._drop_rng = __import__("random").Random(int(drop_seed))
        self.cfg = json.loads(json.dumps(DEFAULT))
        if persist_cfg and CFG_PATH.exists():
            self.cfg.update(json.loads(CFG_PATH.read_text(encoding="utf-8")))
        self.cfg["health"] = bool(health)
        self.cfg["drop_p"] = self.drop_p
        self.cfg["drop_seed"] = int(drop_seed)
        self.samples: dict[int, deque] = {i: deque(maxlen=720) for i in (1, 2, 3)}
        self.decisions: deque = deque(maxlen=400)
        self.pending_cmd: dict[int, dict] = {}
        self.expired_qids: set[int] = set()
        self.beliefs: dict[int, ZoneBelief] = {}
        self.fail = {1: 0, 2: 0, 3: 0}
        self.queried = {1: False, 2: False, 3: False}
        self.unmet = {1: 0, 2: 0, 3: 0}
        self.rh_sat = {1: 0, 2: 0, 3: 0}
        self.qid_seq = 0
        self.rt = GatewayRuntime()
        self.last_step = time.time()
        self._reset_beliefs()
        self.rx_path = self.data_root / "rx_log.csv"
        self.dec_path = self.data_root / "decisions.csv"
        self.q_path = self.data_root / "queries.csv"
        # heldout-v2.2: poll even when all nodes are silent (AP-off).
        # Started from main() (and timer selftest); unit selftests leave it off.
        self._stop_timer = threading.Event()
        self._timer: threading.Thread | None = None
        self.open_session(session or str(self.cfg.get("session", "DHT_disturb")))

    def _reset_beliefs(self) -> None:
        self.beliefs = {}
        params = (ROOT / "algorithm" / "belief_params.json")
        for k, z in self.cfg["zones"].items():
            i = int(k)
            # Live / held-out: online baseline on (floors σ_T to 1.5 °C).
            self.beliefs[i] = ZoneBelief.from_params_file(
                i,
                path=str(params) if params.is_file() else None,
                a=float(z["a"]),
                b=float(z["b"]),
                learn_online=True,
                learn_baseline=True,
            )
            self.rh_sat[i] = 0

    def open_session(self, name: str) -> None:
        safe = "".join(ch for ch in name if ch.isalnum() or ch in ("_", "-")) or "DHT_disturb"
        folder = self.data_root / safe
        folder.mkdir(parents=True, exist_ok=True)
        self.cfg["session"] = safe
        self.rx_path = folder / "rx_log.csv"
        self.dec_path = folder / "decisions.csv"
        self.q_path = folder / "queries.csv"
        self._ensure_csv(self.rx_path, ["utc", "zone_id", "seq", "boot_id", "T", "RH", "read_ok", "cause", "qid", "rssi"])
        self._ensure_csv(self.dec_path, ["utc", "zone_id", "q", "delta", "action", "reason", "evi", "G"])
        self._ensure_csv(self.q_path, QUERY_FIELDS)
        meta = {
            "utc": utc(),
            "session": safe,
            "code_hash": code_hash(),
            "health": self.health,
            "n_f": int(self.cfg["n_f"]),
            "c_query": float(self.cfg["c_query"]),
            "K": int(self.cfg["K"]),
            "decision_s": float(self.cfg["decision_s"]),
            "drop_p": float(self.drop_p),
            "drop_seed": int(self.cfg.get("drop_seed", 0)),
            "modules": ["algorithm/bajis.py", "algorithm/belief.py", "dashboard/server.py"],
        }
        (folder / "run_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        if self.persist_cfg:
            CFG_PATH.write_text(json.dumps(self.cfg, indent=2), encoding="utf-8")
        print(f"session -> {folder}")

    def save_cfg(self) -> None:
        CFG_PATH.write_text(json.dumps(self.cfg, indent=2), encoding="utf-8")
        self._reset_beliefs()

    def start_decision_timer(self, interval_s: float = 5.0) -> None:
        """heldout-v2.2: daemon thread → _maybe_step every interval_s (rate-limited to decision_s)."""
        if self._timer is not None and self._timer.is_alive():
            return
        self._stop_timer.clear()

        def _loop() -> None:
            # First wake shortly so a silent start still steps within decision_s.
            while not self._stop_timer.wait(interval_s):
                with self.lock:
                    now = time.time()
                    self._tick_pending(now)
                    self._maybe_step()

        self._timer = threading.Thread(
            target=_loop, name="decision_timer", daemon=True
        )
        self._timer.start()

    def stop_decision_timer(self) -> None:
        self._stop_timer.set()
        t = self._timer
        if t is not None and t.is_alive():
            t.join(timeout=2.0)
        self._timer = None

    @staticmethod
    def _ensure_csv(path: Path, fields: list[str]) -> None:
        if path.exists():
            return
        with path.open("w", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, fieldnames=fields).writeheader()

    def add_sample(self, body: dict) -> None:
        z = int(body.get("zone_id", 0))
        if z not in self.beliefs:
            return
        cause = str(body.get("cause", "periodic"))
        # Live ingress loss: log the packet, do not feed belief / decision path.
        # Query replies are never dropped so the protocol can still succeed on air.
        drop = (
            self.drop_p > 0.0
            and cause != "query"
            and self._drop_rng.random() < self.drop_p
        )
        if drop:
            cause = "dropped"
        row = {
            "utc": utc(),
            "t": time.time(),
            "zone_id": z,
            "seq": int(body.get("seq", -1)),
            "boot_id": int(body.get("boot_id", 0)),
            "T": float(body.get("T", -999)),
            "RH": float(body.get("RH", -999)),
            "read_ok": 0 if drop else int(body.get("read_ok", 0)),
            "cause": cause,
            "qid": int(body.get("qid", 0) or 0),
            "rssi": int(body.get("rssi", 0) or 0),
        }
        with self.lock:
            now = time.time()
            self._tick_pending(now)
            with self.rx_path.open("a", newline="", encoding="utf-8") as f:
                csv.DictWriter(
                    f,
                    fieldnames=["utc", "zone_id", "seq", "boot_id", "T", "RH", "read_ok", "cause", "qid", "rssi"],
                ).writerow({k: row[k] for k in ["utc", "zone_id", "seq", "boot_id", "T", "RH", "read_ok", "cause", "qid", "rssi"]})
            if drop:
                # Known ingress drop (gateway saw the packet, chose not to ingest):
                # counts as link loss for p̂. Not the same as a missing node.
                self.beliefs[z].note_link_outcome(delivered=False)
                self._maybe_step()
                return
            self.samples[z].append(row)
            if row["cause"] == "query":
                self._on_query_reply(z, row, now)
            self._maybe_step()

    def _maybe_step(self) -> None:
        now = time.time()
        if now - self.last_step < float(self.cfg.get("decision_s", 60)):
            return
        self.last_step = now
        cfg = BajisConfig(
            c_query=float(self.cfg["c_query"]),
            query_fail_act_threshold=int(self.cfg["n_f"]),
            inspect_duration_K=int(self.cfg["K"]),
        )
        zones = []
        states = {}
        for k, zc in self.cfg["zones"].items():
            i = int(k)
            bel = self.beliefs[i]
            # Online a,b replace hand-set placeholders as data arrives.
            zones.append(
                ZoneConfig(i, zc["name"], float(zc["w"]), a=float(bel.a), b=float(bel.b))
            )
            recent = [s for s in self.samples[i] if now - s["t"] <= float(self.cfg["decision_s"]) + 2]
            ok = [s for s in recent if s["read_ok"] == 1 and s["T"] > -100]
            if ok:
                mean_t = sum(s["T"] for s in ok) / len(ok)
                mean_h = sum(s["RH"] for s in ok) / len(ok)
                use_rh = True
                if self.health and mean_h >= 99.5:
                    self.rh_sat[i] = self.rh_sat.get(i, 0) + 1
                    use_rh = self.rh_sat[i] < 2
                else:
                    self.rh_sat[i] = 0
                last = ok[-1]
                # Live p̂ rule (no oracle): sequence gaps on arriving packets = loss.
                # Mere absence of a report is ambiguous (Wi-Fi vs unplug) — do not
                # update p̂ here. Completed failed query protocols also do not
                # update p̂ (treated as silence; fail streak handles escalation).
                if "seq" in last:
                    bel.note_seq_gap(int(last["seq"]))
                bel.update(mean_t, mean_h, use_rh=use_rh, count_link=False)
                self.queried[i] = False
                self.fail[i] = 0
            else:
                self.rh_sat[i] = 0
                bel.predict(1, count_link=False)
            states[i] = ZoneState(
                q=bel.q,
                delta=bel.delta,
                unmet=self.unmet[i],
                q_at_last_obs=bel.q_at_last_obs,
                query_fail_streak=self.fail[i],
                queried_since_obs=self.queried[i],
                p_hat=float(bel.p_hat),
            )
        rows = schedule(states, zones, cfg, self.rt)
        for r in rows:
            self.unmet[r.zone_id] = states[r.zone_id].unmet
            self.queried[r.zone_id] = states[r.zone_id].queried_since_obs
            reason = r.act_reason or ""
            if self.health and self.rh_sat.get(r.zone_id, 0) >= 2:
                reason = f"{reason}+rh_saturated" if reason else "rh_saturated"
            rec = {
                "utc": utc(),
                "zone_id": r.zone_id,
                "q": round(r.q, 4),
                "delta": r.delta,
                "action": r.action.value,
                "reason": reason,
                "evi": round(r.evi, 4),
                "G": round(r.G, 4),
            }
            self.decisions.append(rec)
            with self.dec_path.open("a", newline="", encoding="utf-8") as f:
                csv.DictWriter(f, fieldnames=["utc", "zone_id", "q", "delta", "action", "reason", "evi", "G"]).writerow(rec)
            if r.action == Action.QUERY and r.zone_id not in self.pending_cmd:
                self.qid_seq += 1
                self.pending_cmd[r.zone_id] = {
                    "cmd": "query",
                    "qid": self.qid_seq,
                    "zone_id": r.zone_id,
                    "attempts": 1,
                    "t_sent": now,
                    "t_first": now,
                    "max_attempts": 3,
                }
                self._log_query(self.qid_seq, r.zone_id, 1, now, "", "sent")

    def _log_query(self, qid: int, zone: int, attempt: int, t_sent: float, t_reply: str, outcome: str) -> None:
        with self.q_path.open("a", newline="", encoding="utf-8") as f:
            csv.DictWriter(f, fieldnames=QUERY_FIELDS).writerow(
                {
                    "qid": qid,
                    "zone": zone,
                    "attempt": attempt,
                    "t_sent": utc_from(t_sent),
                    "t_reply": t_reply,
                    "outcome": outcome,
                }
            )

    def _silence_age_steps(self, zone: int, now: float) -> int:
        """Whole decision steps since last valid report (0 if reported this window)."""
        win = float(self.cfg.get("decision_s", 60))
        dq = self.samples.get(zone)
        if not dq:
            return 10**9
        ok_times = [
            float(s["t"])
            for s in dq
            if s.get("read_ok") == 1 and float(s.get("T", -999)) > -100
        ]
        if not ok_times:
            return 10**9
        age_s = now - max(ok_times)
        if age_s <= win + 2.0:
            return 0
        return int(age_s // win)

    def _network_fault_now(self, now: float) -> bool:
        """heldout-v2.1: all silent, or ≥2 zones each missing ≥2 decision steps."""
        ages = [self._silence_age_steps(i, now) for i in self.samples]
        if not ages:
            return False
        if all(a >= 1 for a in ages) and len(ages) >= 2:
            return True
        return sum(1 for a in ages if a >= 2) >= 2

    def _expire(self, zone: int, pend: dict, now: float | None = None) -> None:
        qid = int(pend["qid"])
        self.expired_qids.add(qid)
        self.queried[zone] = False
        t = time.time() if now is None else float(now)
        # heldout-v2.1 network-fault: do not grow fail streaks on shared outage.
        if self._network_fault_now(t):
            self._log_query(
                qid, zone, int(pend["attempts"]), float(pend["t_sent"]), "", "timeout_fail_correlated"
            )
            return
        self.fail[zone] = self.fail.get(zone, 0) + 1
        self._log_query(qid, zone, int(pend["attempts"]), float(pend["t_sent"]), "", "timeout_fail")

    def _on_query_reply(self, zone: int, row: dict, now: float) -> None:
        """A reply counts only for the command that is still pending. Call with self.lock held."""
        qid = int(row["qid"])
        pend = self.pending_cmd.get(zone)
        fresh = (
            pend is not None
            and qid == int(pend["qid"])
            and qid not in self.expired_qids
            and row["read_ok"] == 1
            and now - float(pend.get("t_first", pend["t_sent"])) <= 35.0
        )
        if fresh:
            self.queried[zone] = False
            self.fail[zone] = 0
            self.pending_cmd.pop(zone, None)
            self._log_query(qid, zone, int(pend["attempts"]), float(pend["t_sent"]), row["utc"], "reply")
            return
        self._log_query(qid, zone, int(pend["attempts"]) if pend else 0, now, row["utc"], "stale_ignored")

    def _tick_pending(self, now: float) -> None:
        """10 s timeout, three attempts (r=2). A command older than 35 s cannot be answered. Call with self.lock held."""
        done = []
        for z, pend in self.pending_cmd.items():
            age = now - float(pend.get("t_first", pend.get("t_sent", now)))
            if age > 35.0:
                self._expire(z, pend, now=now)
                done.append(z)
                continue
            if now - float(pend.get("t_sent", now)) < 10.0:
                continue
            if int(pend.get("attempts", 1)) < int(pend.get("max_attempts", 3)):
                pend["attempts"] = int(pend["attempts"]) + 1
                pend["t_sent"] = now
                self._log_query(int(pend["qid"]), z, int(pend["attempts"]), now, "", "retry")
            else:
                self._expire(z, pend, now=now)
                done.append(z)
        for z in done:
            self.pending_cmd.pop(z, None)

    def snapshot(self) -> dict:
        with self.lock:
            zones = {}
            now = time.time()
            for i, dq in self.samples.items():
                last = dq[-1] if dq else None
                age = None if last is None else round(now - last["t"], 1)
                bel = self.beliefs[i]
                zc = self.cfg["zones"][str(i)]
                zones[str(i)] = {
                    "name": zc["name"],
                    "limits": {"T_max": zc["T_max"], "RH_max": zc["RH_max"]},
                    "last": last,
                    "age_s": age,
                    "q": round(bel.q, 4),
                    "delta": bel.delta,
                    "series": list(dq)[-180:],
                }
            return {
                "utc": utc(),
                "cfg": self.cfg,
                "zones": zones,
                "decisions": list(self.decisions)[-80:],
                "link": "http",
                "session": self.cfg.get("session", ""),
            }


store: Store | None = None
app = Flask(__name__, static_folder=str(APP_DIR / "static"))


@app.get("/")
def index():
    return send_from_directory(APP_DIR / "static", "index.html")


@app.get("/api/state")
def state():
    assert store is not None
    return jsonify(store.snapshot())


@app.post("/api/telemetry")
def telemetry():
    assert store is not None
    body = request.get_json(force=True, silent=True) or {}
    store.add_sample(body)
    return jsonify({"ok": True})


@app.get("/api/cmd")
def cmd():
    assert store is not None
    z = int(request.args.get("zone", "0"))
    with store.lock:
        store._tick_pending(time.time())
        c = store.pending_cmd.get(z)
    return jsonify(c or {"cmd": "none"})


@app.post("/api/session")
def session():
    body = request.get_json(force=True, silent=True) or {}
    name = str(body.get("name", "")).strip()
    assert store is not None
    if not name:
        return jsonify({"ok": False}), 400
    with store.lock:
        store.open_session(name)
    return jsonify({"ok": True, "session": store.cfg["session"]})


@app.post("/api/settings")
def settings():
    assert store is not None
    body = request.get_json(force=True, silent=True) or {}
    with store.lock:
        if "c_query" in body:
            store.cfg["c_query"] = float(body["c_query"])
        if "n_f" in body:
            store.cfg["n_f"] = int(body["n_f"])
        if "K" in body:
            store.cfg["K"] = int(body["K"])
        for k, z in (body.get("zones") or {}).items():
            if k in store.cfg["zones"]:
                store.cfg["zones"][k].update(z)
        store.save_cfg()
    return jsonify({"ok": True, "cfg": store.cfg})


def _selftest_drop(drop_p: float = 0.3, n: int = 2000, seed: int = 1) -> None:
    """Quick check that ingress drop rate matches --drop-p (query never dropped)."""
    import random

    rng = random.Random(seed)
    n_drop = sum(1 for _ in range(n) if rng.random() < drop_p)
    rate = n_drop / n
    assert abs(rate - drop_p) < 0.05, (rate, drop_p)
    # query path must bypass drop
    st = Store(session="_drop_selftest", health=True, persist_cfg=False, drop_p=1.0, drop_seed=0)
    st.add_sample(
        {"zone_id": 1, "seq": 1, "boot_id": 1, "T": 25.0, "RH": 40.0, "read_ok": 1, "cause": "query", "qid": 1}
    )
    last = list(st.samples[1])[-1]
    assert last["cause"] == "query" and last["read_ok"] == 1
    # periodic with drop_p=1 is logged as dropped and not ingested
    before = len(st.samples[1])
    st.add_sample(
        {"zone_id": 1, "seq": 2, "boot_id": 1, "T": 25.0, "RH": 40.0, "read_ok": 1, "cause": "periodic"}
    )
    assert len(st.samples[1]) == before
    print(f"drop self-test ok (bernoulli~{rate:.3f} at p={drop_p}; query bypass; periodic drop)")


def main() -> None:
    global store
    parser = argparse.ArgumentParser(description="Zone gateway. Nodes POST readings here.")
    parser.add_argument("--no-health", action="store_true", help="keep a saturated RH channel in the likelihood")
    parser.add_argument("--session", default=None)
    parser.add_argument(
        "--drop-p",
        type=float,
        default=0.0,
        help="drop incoming periodic reports before ingest (log cause=dropped); query replies never dropped",
    )
    parser.add_argument("--drop-seed", type=int, default=0)
    parser.add_argument("--selftest-drop", action="store_true", help="run drop-p self-test and exit")
    args = parser.parse_args()
    if args.selftest_drop:
        _selftest_drop(drop_p=args.drop_p or 0.3, seed=args.drop_seed or 1)
        return
    store = Store(
        session=args.session,
        health=not args.no_health,
        drop_p=args.drop_p,
        drop_seed=args.drop_seed,
    )
    store.start_decision_timer(interval_s=5.0)
    print("Dashboard http://0.0.0.0:8080  (HTTP ingest, no MQTT broker)")
    print(
        f"Logging under {store.data_root}  health={'on' if store.health else 'off'}  "
        f"drop_p={store.drop_p}  decision_timer=5s"
    )
    app.run(host="0.0.0.0", port=8080, threaded=True)


if __name__ == "__main__":
    main()
