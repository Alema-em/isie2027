"""Bench: run gateway locally and keep a pending query for zone 3 (no decision-logic edits).

Usage:
  python scripts/bench_pending_cmd.py
Then point the node at this machine's LAN IP and watch Serial for CMD_JSON_ERR.
"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT / "algorithm"))

import server  # noqa: E402

ZONE = 3


def main() -> None:
    store = server.Store(
        data_root=ROOT / "data",
        session="_bench_pending_cmd",
        health=True,
        persist_cfg=False,
        drop_p=0.0,
    )
    server.store = store
    now = time.time()
    store.qid_seq = 1
    store.pending_cmd[ZONE] = {
        "cmd": "query",
        "qid": 1,
        "zone_id": ZONE,
        "attempts": 1,
        "t_sent": now,
        "t_first": now,
        "max_attempts": 3,
    }
    # Refresh pending forever so _tick_pending does not expire it during the bench.
    def keep_alive() -> None:
        while True:
            time.sleep(2.0)
            with store.lock:
                pend = store.pending_cmd.get(ZONE)
                if not pend:
                    store.pending_cmd[ZONE] = {
                        "cmd": "query",
                        "qid": store.qid_seq or 1,
                        "zone_id": ZONE,
                        "attempts": 1,
                        "t_sent": time.time(),
                        "t_first": time.time(),
                        "max_attempts": 3,
                    }
                else:
                    pend["t_sent"] = time.time()
                    pend["attempts"] = 1

    threading.Thread(target=keep_alive, name="keep_pending", daemon=True).start()
    print(f"pending query for zone {ZONE}; open http://0.0.0.0:8080/api/cmd?zone={ZONE}")
    print("Watch ESP Serial for CMD_JSON_ERR / query TX")
    server.app.run(host="0.0.0.0", port=8080, threaded=True)


if __name__ == "__main__":
    main()
