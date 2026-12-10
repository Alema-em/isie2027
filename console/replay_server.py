#!/usr/bin/env python3
"""Replay a finished session folder for the operator console.

Serves console/index.html and reconstructs GET /api/state from rx_log.csv +
decisions.csv so the console can screenshot historical unplug / AP-off windows.

  python console/replay_server.py data/DHT_heldout1_pi/from_pi --speed 30
  open http://127.0.0.1:8765/

Read-only. Does not touch the live gateway or algorithm.
"""

from __future__ import annotations

import argparse
import csv
import json
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
CONSOLE_DIR = Path(__file__).resolve().parent

DEFAULT_CFG = {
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


def parse_utc(s: str) -> float:
    s = (s or "").strip()
    if not s:
        raise ValueError("empty utc")
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    return datetime.fromisoformat(s).timestamp()


def fmt_utc(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")


def load_csv(path: Path) -> list[dict]:
    if not path.exists():
        raise FileNotFoundError(path)
    # Some Pi pulls contain NUL-padded garbage after a truncated write; strip it.
    raw = path.read_bytes().replace(b"\x00", b"")
    text = raw.decode("utf-8", errors="replace")
    rows = list(csv.DictReader(text.splitlines()))
    clean: list[dict] = []
    for row in rows:
        utc = (row.get("utc") or "").strip()
        if not utc or not utc[0].isdigit():
            continue
        clean.append(row)
    return clean


class ReplayClock:
    def __init__(self, t0: float, t1: float, speed: float) -> None:
        self.t0 = t0
        self.t1 = t1
        self.speed = max(0.1, float(speed))
        self.playing = True
        self._lock = threading.RLock()
        self._anchor_wall = time.time()
        self._anchor_virt = t0

    def now(self) -> float:
        with self._lock:
            if self.playing:
                virt = self._anchor_virt + (time.time() - self._anchor_wall) * self.speed
                if virt >= self.t1:
                    self.playing = False
                    self._anchor_virt = self.t1
                    self._anchor_wall = time.time()
                    return self.t1
                return virt
            return self._anchor_virt

    def seek(self, ts: float) -> None:
        with self._lock:
            self._anchor_virt = min(max(ts, self.t0), self.t1)
            self._anchor_wall = time.time()

    def set_speed(self, speed: float) -> None:
        with self._lock:
            # re-anchor so speed change does not jump
            if self.playing:
                cur = self._anchor_virt + (time.time() - self._anchor_wall) * self.speed
                self._anchor_virt = min(max(cur, self.t0), self.t1)
                self._anchor_wall = time.time()
            self.speed = max(0.1, float(speed))

    def toggle(self) -> bool:
        with self._lock:
            if self.playing:
                cur = self._anchor_virt + (time.time() - self._anchor_wall) * self.speed
                self._anchor_virt = min(max(cur, self.t0), self.t1)
                self._anchor_wall = time.time()
                self.playing = False
            else:
                self._anchor_wall = time.time()
                self.playing = True
            return self.playing

    def meta(self) -> dict:
        with self._lock:
            return {
                "playing": self.playing,
                "speed": self.speed,
                "t0": fmt_utc(self.t0),
                "t1": fmt_utc(self.t1),
                "utc": fmt_utc(self.now()),
            }


class SessionReplay:
    def __init__(self, folder: Path, speed: float) -> None:
        self.folder = folder.resolve()
        self.session = self.folder.name
        self.rx = load_csv(self.folder / "rx_log.csv")
        self.dec = load_csv(self.folder / "decisions.csv")
        for row in self.rx:
            row["_t"] = parse_utc(row["utc"])
            row["zone_id"] = str(row["zone_id"])
            try:
                row["T"] = float(row["T"]) if row.get("T") not in ("", None) else None
            except ValueError:
                row["T"] = None
            try:
                row["RH"] = float(row["RH"]) if row.get("RH") not in ("", None) else None
            except ValueError:
                row["RH"] = None
            try:
                row["t"] = row["_t"]
            except Exception:
                pass
        for row in self.dec:
            row["_t"] = parse_utc(row["utc"])
            row["zone_id"] = str(row["zone_id"])
            for k in ("q", "delta", "evi", "G"):
                try:
                    row[k] = float(row[k]) if row.get(k) not in ("", None) else 0.0
                except ValueError:
                    row[k] = 0.0
        times = [r["_t"] for r in self.rx] + [r["_t"] for r in self.dec]
        if not times:
            raise SystemExit(f"No timestamps in {self.folder}")
        self.clock = ReplayClock(min(times), max(times), speed)
        cfg_path = ROOT / "dashboard" / "config.json"
        self.cfg = json.loads(json.dumps(DEFAULT_CFG))
        if cfg_path.exists():
            try:
                self.cfg.update(json.loads(cfg_path.read_text(encoding="utf-8")))
            except Exception:
                pass
        self.cfg["session"] = str(self.folder.relative_to(ROOT)) if self.folder.is_relative_to(ROOT) else str(self.folder)

    def snapshot(self) -> dict:
        now = self.clock.now()
        zones: dict[str, dict] = {}
        for zid in ("1", "2", "3"):
            zc = self.cfg["zones"][zid]
            rows = [r for r in self.rx if r["zone_id"] == zid and r["_t"] <= now]
            last = rows[-1] if rows else None
            series = rows[-180:]
            age = None if last is None else round(now - last["_t"], 1)
            # latest decision fields for belief display
            drows = [d for d in self.dec if d["zone_id"] == zid and d["_t"] <= now]
            bel = drows[-1] if drows else None
            last_payload = None
            if last is not None:
                last_payload = {
                    "utc": last["utc"],
                    "t": last["_t"],
                    "T": last["T"],
                    "RH": last["RH"],
                    "zone_id": int(zid),
                    "seq": last.get("seq"),
                    "cause": last.get("cause"),
                    "rssi": last.get("rssi"),
                }
            zones[zid] = {
                "name": zc.get("name", f"zone{zid}"),
                "limits": {"T_max": zc.get("T_max", 30.0), "RH_max": zc.get("RH_max", 70.0)},
                "last": last_payload,
                "age_s": age,
                "q": round(float(bel["q"]), 4) if bel else 0.0,
                "delta": int(bel["delta"]) if bel else 0,
                "series": [
                    {
                        "utc": s["utc"],
                        "t": s["_t"],
                        "T": s["T"],
                        "RH": s["RH"],
                        "zone_id": int(zid),
                    }
                    for s in series
                ],
            }
        decisions = [
            {
                "utc": d["utc"],
                "zone_id": int(d["zone_id"]),
                "q": d["q"],
                "delta": int(d["delta"]),
                "action": d.get("action") or "wait",
                "reason": d.get("reason") or "",
                "evi": d["evi"],
                "G": d["G"],
            }
            for d in self.dec
            if d["_t"] <= now
        ][-80:]
        return {
            "utc": fmt_utc(now),
            "cfg": self.cfg,
            "zones": zones,
            "decisions": decisions,
            "link": "replay",
            "session": self.cfg.get("session", self.session),
            "replay": self.clock.meta(),
        }


def make_handler(replay: SessionReplay):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:  # quieter
            if "/api/" in (args[0] if args else ""):
                return
            super().log_message(fmt, *args)

        def _json(self, code: int, obj: dict) -> None:
            body = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b"{}"
            try:
                return json.loads(raw.decode("utf-8") or "{}")
            except json.JSONDecodeError:
                return {}

        def do_OPTIONS(self) -> None:  # noqa: N802
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if path in ("/", "/index.html"):
                data = (CONSOLE_DIR / "index.html").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if path == "/api/state":
                self._json(200, replay.snapshot())
                return
            if path == "/api/replay/meta":
                self._json(200, {**replay.clock.meta(), "session": replay.cfg.get("session")})
                return
            if path.startswith("/data/"):
                # optional raw CSV browse under session folder
                rel = path[len("/data/") :]
                target = (replay.folder / rel).resolve()
                if not str(target).startswith(str(replay.folder)) or not target.is_file():
                    self.send_error(404)
                    return
                data = target.read_bytes()
                self.send_response(200)
                ctype = "text/csv" if target.suffix == ".csv" else "application/octet-stream"
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            self.send_error(404)

        def do_POST(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            body = self._read_json()
            if path == "/api/replay/seek":
                utc = str(body.get("utc") or "").strip()
                try:
                    replay.clock.seek(parse_utc(utc))
                except Exception as exc:
                    self._json(400, {"ok": False, "error": str(exc)})
                    return
                self._json(200, {"ok": True, **replay.clock.meta()})
                return
            if path == "/api/replay/speed":
                replay.clock.set_speed(float(body.get("speed", replay.clock.speed)))
                self._json(200, {"ok": True, **replay.clock.meta()})
                return
            if path == "/api/replay/toggle":
                playing = replay.clock.toggle()
                self._json(200, {"ok": True, "playing": playing, **replay.clock.meta()})
                return
            self.send_error(404)

    return Handler


def main() -> None:
    ap = argparse.ArgumentParser(description="Operator console CSV replay server")
    ap.add_argument("session", type=Path, help="Session folder with rx_log.csv + decisions.csv")
    ap.add_argument("--speed", type=float, default=30.0, help="Playback speed multiplier (default 30)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--seek", default="", help="Optional start UTC, e.g. 2026-12-09T21:13:00Z")
    args = ap.parse_args()

    session = args.session
    if not session.is_absolute():
        session = (ROOT / session).resolve()
    replay = SessionReplay(session, speed=args.speed)
    if args.seek:
        replay.clock.seek(parse_utc(args.seek))
        replay.clock.playing = False

    httpd = ThreadingHTTPServer((args.host, args.port), make_handler(replay))
    print(f"Replay session: {session}")
    print(f"Range: {fmt_utc(replay.clock.t0)} → {fmt_utc(replay.clock.t1)}")
    print(f"Speed: {args.speed}×  |  Open http://{args.host}:{args.port}/")
    print("Endpoints: GET /api/state  POST /api/replay/seek|speed|toggle  GET /api/replay/meta")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
