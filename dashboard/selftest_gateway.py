"""Gateway self-tests. Uses a temp folder, not a live session.

1. A zone that never answers reaches fail=2 and is escalated (others still report).
2. A zone that answers on the second attempt is not escalated.
3. A late reply after the command expired does not clear the fail count.
4. With health on, a second step at 21 C / 100 % RH does not Act.
5. A fresh report clears a fail streak, so the zone is not dispatched.
6. When ≥2 zones are silent, query timeouts do not grow the fail streak.
7. heldout-v2.2: with no packets, the decision timer still writes one row/zone per decision_s.
"""

from __future__ import annotations

import csv
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dashboard"))
sys.path.insert(0, str(ROOT / "algorithm"))

from bajis import Action, ZoneConfig, ZoneState, schedule  # noqa: E402
import server  # noqa: E402


def _rows(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _keep_others_reporting(store: server.Store, now: float, silent: set[int]) -> None:
    """Fresh samples so only `silent` zones count as S for correlated-silence."""
    for z in (1, 2, 3):
        if z in silent:
            continue
        store.samples[z].append(
            {
                "t": now,
                "utc": server.utc_from(now) if hasattr(server, "utc_from") else "",
                "zone_id": z,
                "seq": 1,
                "boot_id": 1,
                "T": 22.0,
                "RH": 50.0,
                "read_ok": 1,
                "cause": "sample",
                "qid": 0,
                "rssi": 0,
            }
        )


def _issue(store: server.Store, zone: int, now: float) -> int:
    store.qid_seq += 1
    qid = store.qid_seq
    store.pending_cmd[zone] = {
        "cmd": "query",
        "qid": qid,
        "zone_id": zone,
        "attempts": 1,
        "t_sent": now,
        "t_first": now,
        "max_attempts": 3,
    }
    store._log_query(qid, zone, 1, now, "", "sent")
    return qid


def _exhaust(store: server.Store, now: float) -> None:
    for k in range(1, 4):
        store._tick_pending(now + 10.0 * k)


def test_never_answers(folder: Path) -> None:
    store = server.Store(data_root=folder, session="never", health=True, persist_cfg=False)
    t0 = 1_000_000.0
    # S=1: zones 2 and 3 keep reporting so the ladder still escalates zone 1.
    _keep_others_reporting(store, t0, silent={1})
    _issue(store, 1, t0)
    _exhaust(store, t0)
    assert store.fail[1] == 1, store.fail
    assert 1 not in store.pending_cmd
    t1 = t0 + 40.0
    _keep_others_reporting(store, t1, silent={1})
    _issue(store, 1, t1)
    _exhaust(store, t1)
    assert store.fail[1] == 2, store.fail
    outcomes = [r["outcome"] for r in _rows(store.q_path)]
    assert outcomes.count("retry") == 4, outcomes
    assert outcomes.count("timeout_fail") == 2, outcomes
    st = ZoneState(q=0.2, delta=2, query_fail_streak=store.fail[1], queried_since_obs=False, p_hat=0.05, q_at_last_obs=0.1)
    # Single-zone schedule: no correlated silence.
    rows = schedule(
        {1: st},
        [ZoneConfig(1, "electronics", 1.5, a=0.03, b=0.12)],
        correlated_silence=True,
    )
    assert rows[0].action == Action.ACT, rows[0]
    assert rows[0].act_reason == "failed_query", rows[0].act_reason
    print("SELFTEST never-answers: fail=2, Act reason=failed_query")


def test_correlated_silence_no_fail_increment(folder: Path) -> None:
    store = server.Store(data_root=folder, session="corr", health=True, persist_cfg=False)
    t0 = 2_000_000.0
    # No samples anywhere → S=3; timeouts must not grow fail streaks.
    _issue(store, 1, t0)
    _issue(store, 2, t0)
    _exhaust(store, t0)
    assert store.fail[1] == 0, store.fail
    assert store.fail[2] == 0, store.fail
    outcomes = [r["outcome"] for r in _rows(store.q_path)]
    assert outcomes.count("timeout_fail_correlated") >= 2, outcomes
    print("SELFTEST correlated-silence: fail stays 0, timeout_fail_correlated logged")


def test_answers_on_second(folder: Path) -> None:
    store = server.Store(data_root=folder, session="second", health=True, persist_cfg=False)
    t0 = time.time()
    _keep_others_reporting(store, t0, silent={1})
    qid = _issue(store, 1, t0)
    store._tick_pending(t0 + 10.0)
    assert store.pending_cmd[1]["attempts"] == 2
    store.add_sample(
        {
            "zone_id": 1,
            "seq": 1,
            "boot_id": 1,
            "T": 22.0,
            "RH": 50.0,
            "read_ok": 1,
            "cause": "query",
            "qid": qid,
        }
    )
    assert store.fail[1] == 0, store.fail
    assert 1 not in store.pending_cmd
    outcomes = [r["outcome"] for r in _rows(store.q_path)]
    assert "retry" in outcomes and "reply" in outcomes, outcomes
    st = ZoneState(q=0.2, delta=2, query_fail_streak=0, queried_since_obs=False, p_hat=0.05, q_at_last_obs=0.1)
    rows = schedule({1: st}, [ZoneConfig(1, "electronics", 1.5, a=0.03, b=0.12)])
    assert rows[0].action != Action.ACT or rows[0].act_reason != "failed_query"
    assert rows[0].act_reason != "failed_query"
    print("SELFTEST second-attempt: fail=0, not escalated, action=" + rows[0].action.value)


def test_stale_reply(folder: Path) -> None:
    store = server.Store(data_root=folder, session="stale", health=True, persist_cfg=False)
    t0 = 1_000_000.0
    _keep_others_reporting(store, t0, silent={1})
    qid = _issue(store, 1, t0)
    _exhaust(store, t0)
    assert store.fail[1] == 1
    store.add_sample(
        {
            "zone_id": 1,
            "seq": 2,
            "boot_id": 1,
            "T": 22.0,
            "RH": 50.0,
            "read_ok": 1,
            "cause": "query",
            "qid": qid,
        }
    )
    assert store.fail[1] == 1, store.fail
    outcomes = [r["outcome"] for r in _rows(store.q_path)]
    assert "stale_ignored" in outcomes, outcomes
    print("SELFTEST stale reply: fail stays 1")


def test_health(folder: Path) -> None:
    store = server.Store(data_root=folder, session="health", health=True, persist_cfg=False)
    store.cfg["decision_s"] = 0
    store.last_step = 0
    store.rh_sat[1] = 1
    store.add_sample({"zone_id": 1, "seq": 1, "boot_id": 1, "T": 21.0, "RH": 100.0, "read_ok": 1, "cause": "sample"})
    rec = [d for d in store.decisions if d["zone_id"] == 1][-1]
    assert "rh_saturated" in rec["reason"], rec
    assert rec["action"] != "act", rec
    off = server.Store(data_root=folder, session="healthoff", health=False, persist_cfg=False)
    off.cfg["decision_s"] = 0
    off.last_step = 0
    off.rh_sat[1] = 1
    off.add_sample({"zone_id": 1, "seq": 1, "boot_id": 1, "T": 21.0, "RH": 100.0, "read_ok": 1, "cause": "sample"})
    rec2 = [d for d in off.decisions if d["zone_id"] == 1][-1]
    assert "rh_saturated" not in rec2["reason"], rec2
    print("SELFTEST health: saturated step is not Act; --no-health leaves the reason clear")


def test_report_clears_fail(folder: Path) -> None:
    store = server.Store(data_root=folder, session="clearfail", health=True, persist_cfg=False)
    store.cfg["decision_s"] = 0
    store.last_step = 0
    store.fail[1] = 2
    store.add_sample({"zone_id": 1, "seq": 1, "boot_id": 1, "T": 21.0, "RH": 50.0, "read_ok": 1, "cause": "sample"})
    assert store.fail[1] == 0, store.fail
    rec = [d for d in store.decisions if d["zone_id"] == 1][-1]
    assert rec["action"] != "act", rec
    assert "failed_query" not in rec["reason"], rec
    print("SELFTEST fresh report: fail cleared, not Act")


def test_timer_steps_while_silent(folder: Path) -> None:
    """heldout-v2.2: with no packets, the timer still produces one row/zone per decision_s.

    Accelerated: decision_s=1.0 for ~12 s of silence ≈ 10+ steps (same contract as
    10 min at decision_s=60). Live acceptance remains one row/zone/minute.
    """
    store = server.Store(data_root=folder, session="timer_silent", health=True, persist_cfg=False)
    store.cfg["decision_s"] = 1.0
    store.last_step = time.time() - 2.0
    before = len(_rows(store.dec_path))
    store.start_decision_timer(interval_s=0.2)
    try:
        time.sleep(12.0)
    finally:
        store.stop_decision_timer()
    rows = _rows(store.dec_path)
    after = len(rows)
    gained = after - before
    assert gained >= 30, (gained, "expected >=10 steps x 3 zones")
    by_zone = {}
    for r in rows[before:]:
        by_zone[r["zone_id"]] = by_zone.get(r["zone_id"], 0) + 1
    for z in ("1", "2", "3"):
        assert by_zone.get(z, 0) >= 10, by_zone
    print(
        f"SELFTEST timer-silent: {gained} decision rows in ~12 s "
        f"(decision_s=1; zones={by_zone})"
    )


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        test_never_answers(root / "a")
        test_correlated_silence_no_fail_increment(root / "a2")
        test_answers_on_second(root / "b")
        test_stale_reply(root / "c")
        test_health(root / "d")
        test_report_clears_fail(root / "e")
        test_timer_steps_while_silent(root / "f")
    print("SELFTEST OK")


if __name__ == "__main__":
    main()
