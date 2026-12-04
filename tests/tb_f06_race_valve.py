"""tannbark-06 · 争用段红测/回归：

争用键「阀位喷淋锁」。三面假绿分治中的争用面——
断言「阀位喷淋锁双成」（两个并发喷淋请求都成功、正式区增两行）必须为红：
即修复后该双成现象在任何并发突发下都不得发生。

三层断言（分治，不单点救齐）：
  A. 锁原语：两个独立连接顺序认领同一键，后者必被唯一键裁决拒绝；
  B. 确定性持锁：外部持锁期间，另一路走完整 open_spray 必被
     mutex.LockBusyError 拒绝且正式区不增行；
  C. 真实并发突发：屏障在「锁认领入口」同步两个线程（测试侧只加屏障，
     不改生产语义），各持独立 sqlite 连接打 open_spray，多轮断言
     「同轮双成 == 0」且至少一轮真实观测到锁拒绝；同单号双请求时
     正式行至多一行。

并发双请求的 HTTP 端到端脚本见仓库根 race_tb_f06_valve.py。
"""
from __future__ import annotations

import threading
import uuid

import pytest

from backend import mutex, spray_control_flow, store, degrease_valve_flow as valve_svc
from tests.tb_f06_support import LOCK_KEY, RACE_COPY, RACE_VALVE, make_conn

pytestmark = pytest.mark.tb_f06

TANNER = {"username": "tanner", "display_name": "鞣制工", "role": "工段长"}


def _fresh_true_receipt(conn, valve_code: str = RACE_VALVE) -> None:
    valve_svc.record_receipt(
        conn,
        valve_code,
        reported_state="通",
        verified_state="真通",
        verified_true=True,
        note="争用段真通回执（当前时刻，同窗）",
    )


def test_f06_race_copy_string_locked():
    assert RACE_COPY == "阀位喷淋锁双成"


# ---------------------------------------------------------------------------
# A. 锁原语 + 确定性持锁争用
# ---------------------------------------------------------------------------

def test_f06_race_named_lock_primitive_mutual_exclusion(tmp_path):
    db = tmp_path / "race_lock.db"
    c1 = make_conn(db, tag="race_lock")
    c2 = store.connect(db)

    mutex.acquire_named(c1, LOCK_KEY, "holder-A")
    with pytest.raises(mutex.LockBusyError) as ei:
        mutex.acquire_named(c2, LOCK_KEY, "holder-B")
    assert LOCK_KEY in str(ei.value)

    mutex.release_named(c1, LOCK_KEY, "holder-A")
    mutex.acquire_named(c2, LOCK_KEY, "holder-B")
    mutex.release_named(c2, LOCK_KEY, "holder-B")
    c1.close()
    c2.close()


def test_f06_race_held_lock_blocks_full_spray_and_no_formal_row(tmp_path):
    db = tmp_path / "race_hold.db"
    holder_conn = make_conn(db, tag="race_hold")
    worker_conn = store.connect(db)
    _fresh_true_receipt(holder_conn)

    mutex.acquire_named(holder_conn, LOCK_KEY, "race-holder-001")
    before = worker_conn.execute("SELECT COUNT(*) FROM spray_records").fetchone()[0]

    with pytest.raises(mutex.LockBusyError) as ei:
        spray_control_flow.open_spray(
            worker_conn,
            TANNER,
            spray_code="SPY-RACE-BLOCKED-01",
            valve_code=RACE_VALVE,
        )
    assert LOCK_KEY in str(ei.value)

    after = worker_conn.execute("SELECT COUNT(*) FROM spray_records").fetchone()[0]
    assert after == before
    assert (
        worker_conn.execute(
            "SELECT COUNT(*) FROM spray_records WHERE spray_code=?",
            ("SPY-RACE-BLOCKED-01",),
        ).fetchone()[0]
        == 0
    )

    mutex.release_named(holder_conn, LOCK_KEY, "race-holder-001")
    holder_conn.close()
    worker_conn.close()


# ---------------------------------------------------------------------------
# C. 真实并发：在锁认领入口加测试屏障，保证两路争用落在持锁窗口内
# ---------------------------------------------------------------------------

def _dual_open(db, code_a: str, code_b: str):
    """两个线程各持独立连接并发 open_spray；返回 outcomes 列表。

    测试屏障只包裹 ``mutex.acquire_named`` 入口：两路必须同时进入真实
    认领才放行，SQLite 主键/写锁裁决与快速失败全部走生产代码。
    """
    import backend.mutex as mutex_mod

    outcomes: list[tuple[int, str, str]] = []
    olock = threading.Lock()
    enter_barrier = threading.Barrier(2)
    real_acquire = mutex_mod.acquire_named

    def coordinated_acquire(conn, key, holder):
        enter_barrier.wait(timeout=15)
        return real_acquire(conn, key, holder)

    mutex_mod.acquire_named = coordinated_acquire
    try:
        def worker(idx: int, code: str) -> None:
            c = store.connect(db)
            try:
                try:
                    res = spray_control_flow.open_spray(
                        c, TANNER, spray_code=code, valve_code=RACE_VALVE
                    )
                    with olock:
                        outcomes.append((idx, "ok", res["item"]["spray_code"]))
                except Exception as exc:
                    with olock:
                        outcomes.append((idx, "err", f"{type(exc).__name__}:{exc}"))
            finally:
                c.close()

        t1 = threading.Thread(target=worker, args=(0, code_a), name="race-dual-a")
        t2 = threading.Thread(target=worker, args=(1, code_b), name="race-dual-b")
        t1.start()
        t2.start()
        t1.join(timeout=30)
        t2.join(timeout=30)
        assert not t1.is_alive() and not t2.is_alive(), "并发工作线程超时"
    finally:
        mutex_mod.acquire_named = real_acquire

    return outcomes


def _is_lock_busy(item: tuple[int, str, str]) -> bool:
    return item[1] == "err" and item[2].startswith("LockBusyError") and LOCK_KEY in item[2]


def test_f06_race_dual_concurrent_never_double_success(tmp_path):
    db = tmp_path / "race_burst.db"
    seed = make_conn(db, tag="race_burst")
    _fresh_true_receipt(seed)
    seed.close()

    rounds = 8
    double_success_rounds = 0
    contended_rounds = 0
    total_ok = 0
    last_outcomes: list[tuple[int, str, str]] = []
    for i in range(rounds):
        codes = (
            f"SPY-R{i}-A-{uuid.uuid4().hex[:8]}",
            f"SPY-R{i}-B-{uuid.uuid4().hex[:8]}",
        )
        outcomes = _dual_open(db, codes[0], codes[1])
        last_outcomes = outcomes
        ok_n = sum(1 for o in outcomes if o[1] == "ok")
        busy_n = sum(1 for o in outcomes if _is_lock_busy(o))
        double_success_rounds += int(ok_n == 2)
        contended_rounds += int(busy_n >= 1)
        total_ok += ok_n

    # 核心断言：「阀位喷淋锁双成」一旦出现即红
    assert double_success_rounds == 0, f"出现双成轮次：{last_outcomes}"
    assert total_ok <= rounds
    # 必须真实观测到锁争用拒绝，否则测试是空转绿
    assert contended_rounds >= 1, "并发突发从未触发阀位喷淋锁争用，测试无效"

    check = store.connect(db)
    try:
        leftover = check.execute(
            "SELECT COUNT(*) FROM named_locks WHERE lock_key=?", (LOCK_KEY,)
        ).fetchone()[0]
        assert leftover == 0
        formal = check.execute(
            "SELECT COUNT(*) FROM spray_records WHERE valve_code=?", (RACE_VALVE,)
        ).fetchone()[0]
        assert formal == total_ok
        bad_window = check.execute(
            """
            SELECT COUNT(*) FROM spray_records s
            JOIN valve_receipts r ON r.receipt_code = s.receipt_code
            WHERE s.valve_code=? AND r.verified_true=0
            """,
            (RACE_VALVE,),
        ).fetchone()[0]
        assert bad_window == 0
    finally:
        check.close()


def test_f06_race_concurrent_same_spray_code_unique(tmp_path):
    """同单号双请求：锁 + 唯一约束，正式区同单号至多一行，绝无双成。"""
    db = tmp_path / "race_code.db"
    seed = make_conn(db, tag="race_code")
    _fresh_true_receipt(seed)
    seed.close()

    code = "SPY-RACE-SAME-CODE"
    outcomes = _dual_open(db, code, code)

    ok_n = sum(1 for o in outcomes if o[1] == "ok")
    err_types = [o[2].split(":", 1)[0] for o in outcomes if o[1] == "err"]
    assert ok_n == 1, outcomes  # 一成
    assert len(outcomes) == 2
    assert any(t in ("LockBusyError", "RuleError") for t in err_types), outcomes

    check = store.connect(db)
    try:
        n = check.execute(
            "SELECT COUNT(*) FROM spray_records WHERE spray_code=?", (code,)
        ).fetchone()[0]
        assert n == 1  # 正式区同单号只能有一行
        double = check.execute(
            "SELECT COUNT(*) FROM spray_records WHERE spray_code=? GROUP BY spray_code HAVING COUNT(*)>1",
            (code,),
        ).fetchall()
        assert double == []
    finally:
        check.close()
