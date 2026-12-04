"""tannbark-06 · 甲侧落库边界红测/回归：

主链路「脱脂溶剂蒸汽阀位假通禁开喷淋」。
正确性口径（择一写死，禁止两路并用）：**甲路径** ——
阀位真通核验与正式喷淋写入捆进同一数据库事务；
阀位假通 / 回执与喷淋戳不同窗 / 单号冲突等任一失败，事务回滚，
正式喷淋区（spray_records，zone='formal'）不增行。

本文件逐字锚定交接第二联甲侧抄录：「假通仍增正式喷淋行」——
该事故指纹在修复后必须被断言为**不发生**。

先用夹具「阀位假通却开喷淋」（fixtures/tb_f06_valve_spray.json）复现事故，
pytest 先红（被测服务/接口/页面尚不存在），见红后方可改源码。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from backend import mutex, policy, spray_control_flow, degrease_valve_flow as valve_svc
from tests.tb_f06_support import (
    INCIDENT_SPRAY,
    INCIDENT_VALVE,
    JIA_COPY,
    LOCK_KEY,
    MAIN_LINK,
    TRUE_VALVE,
    incident_valve,
    load_fixture,
    login,
    make_conn,
)

pytestmark = pytest.mark.tb_f06

TANNER = {"username": "tanner", "display_name": "鞣制工", "role": "工段长"}


# ---------------------------------------------------------------------------
# 0. 夹具对读：事故指纹「己班蒸汽阀位假通却开脱脂喷淋」
#    必须与夹具「阀位假通却开喷淋」同窗对读，禁止只改页面角标。
# ---------------------------------------------------------------------------

def test_f06_fixture_name_and_fingerprint_read_together():
    fx = load_fixture()
    assert fx["name"] == "阀位假通却开喷淋"
    assert fx["incident_fingerprint"] == "己班蒸汽阀位假通却开脱脂喷淋"
    assert fx["main_link"] == MAIN_LINK
    assert fx["lock_key"] == LOCK_KEY
    iv = incident_valve(fx)
    # 事故阀：上报是「通」，真通核验是「假通」——假通的本质是回执与实情背离
    assert iv["valve_code"] == INCIDENT_VALVE
    assert iv["reported_state"] == "通"
    assert iv["verified_state"] == "假通"
    assert iv["verified_true"] == 0
    assert fx["spray_attempt"]["spray_code"] == INCIDENT_SPRAY
    # 交接抄录串必须与题面逐字一致
    assert JIA_COPY == "假通仍增正式喷淋行"


# ---------------------------------------------------------------------------
# 1. 甲路径核心断言：假通开喷淋 → 拒绝，正式喷淋区不增行
#    （红测锚点：修复前若系统照事故逻辑写入，本断言即失败）
# ---------------------------------------------------------------------------

def test_f06_jia_false_connect_must_not_add_formal_spray_row(tmp_path):
    conn = make_conn(tmp_path / "jia_false.db")
    before = conn.execute("SELECT COUNT(*) FROM spray_records").fetchone()[0]

    with pytest.raises(policy.RuleError) as ei:
        spray_control_flow.open_spray(
            conn, TANNER, spray_code=INCIDENT_SPRAY, valve_code=INCIDENT_VALVE
        )

    msg = str(ei.value)
    assert "假通" in msg
    assert "禁开喷淋" in msg or "禁止" in msg
    # 落库边界可断言：正式区总行数不变，事故喷淋单号一行都不得落库
    after = conn.execute("SELECT COUNT(*) FROM spray_records").fetchone()[0]
    assert after == before == 0
    leaked = conn.execute(
        "SELECT COUNT(*) FROM spray_records WHERE spray_code=?", (INCIDENT_SPRAY,)
    ).fetchone()[0]
    assert leaked == 0
    # 事务失败后命名锁必须已释放，不得留下持锁残行
    lock = conn.execute(
        "SELECT holder FROM named_locks WHERE lock_key=?", (LOCK_KEY,)
    ).fetchone()
    assert lock is None
    conn.close()


def test_f06_jia_false_connect_via_http_returns_400_and_no_row(client):
    headers = login(client)
    r = client.post(
        "/api/degrease/spray/open",
        headers=headers,
        json={"spray_code": INCIDENT_SPRAY, "valve_code": INCIDENT_VALVE},
    )
    assert r.status_code == 400, r.text
    assert "假通" in r.json()["error"]
    assert "禁开喷淋" in r.json()["error"] or "禁止" in r.json()["error"]

    listed = client.get("/api/degrease/sprays", headers=headers)
    assert listed.status_code == 200
    codes = [it["spray_code"] for it in listed.json()["items"]]
    assert INCIDENT_SPRAY not in codes
    assert codes == []


def test_f06_jia_viewer_role_cannot_open_spray(client):
    headers = login(client, "viewer", "bark-demo")
    r = client.post(
        "/api/degrease/spray/open",
        headers=headers,
        json={"spray_code": "SPY-VIEWER-01", "valve_code": TRUE_VALVE},
    )
    assert r.status_code == 401


# ---------------------------------------------------------------------------
# 2. 甲路径正向：真通回执与喷淋戳同窗 → 同一事务增一行正式喷淋
# ---------------------------------------------------------------------------

def test_f06_jia_true_connect_same_window_writes_one_formal_row(tmp_path):
    conn = make_conn(tmp_path / "jia_true.db")
    # 重新盖一枚当前时刻的真通回执，确保与喷淋戳同窗
    receipt = valve_svc.record_receipt(
        conn,
        TRUE_VALVE,
        reported_state="通",
        verified_state="真通",
        verified_true=True,
        note="甲路径正向：三方一致真通",
    )

    result = spray_control_flow.open_spray(
        conn, TANNER, spray_code="SPY-JIA-TRUE-01", valve_code=TRUE_VALVE, note="甲正向"
    )
    row = result["item"]
    assert row["spray_code"] == "SPY-JIA-TRUE-01"
    assert row["zone"] == "formal"
    assert row["status"] == "已开"
    assert row["receipt_code"] == receipt["receipt_code"]
    assert result["path"] == "甲"

    rows = conn.execute(
        "SELECT * FROM spray_records WHERE spray_code=?", ("SPY-JIA-TRUE-01",)
    ).fetchall()
    assert len(rows) == 1  # 正式区恰好一行
    delta = abs(
        (
            datetime.fromisoformat(row["opened_at"])
            - datetime.fromisoformat(receipt["receipted_at"])
        ).total_seconds()
    )
    assert delta <= policy.VALVE_SPRAY_WINDOW_SEC
    conn.close()


def test_f06_jia_stale_receipt_outside_window_rejected_no_row(tmp_path):
    conn = make_conn(tmp_path / "jia_stale.db")
    old = (datetime.now(timezone.utc) - timedelta(seconds=policy.VALVE_SPRAY_WINDOW_SEC + 60)).replace(
        microsecond=0
    ).isoformat()
    valve_svc.record_receipt(
        conn,
        TRUE_VALVE,
        reported_state="通",
        verified_state="真通",
        verified_true=True,
        note="陈旧真通回执",
        at=old,
    )
    before = conn.execute("SELECT COUNT(*) FROM spray_records").fetchone()[0]
    with pytest.raises(policy.RuleError) as ei:
        spray_control_flow.open_spray(
            conn, TANNER, spray_code="SPY-JIA-STALE-01", valve_code=TRUE_VALVE
        )
    assert "同窗" in str(ei.value) or "窗口" in str(ei.value)
    after = conn.execute("SELECT COUNT(*) FROM spray_records").fetchone()[0]
    assert after == before
    conn.close()


def test_f06_jia_duplicate_spray_code_rejected_without_extra_row(tmp_path):
    conn = make_conn(tmp_path / "jia_dup.db")
    valve_svc.record_receipt(
        conn, TRUE_VALVE, reported_state="通", verified_state="真通", verified_true=True
    )
    spray_control_flow.open_spray(
        conn, TANNER, spray_code="SPY-JIA-DUP-01", valve_code=TRUE_VALVE
    )
    with pytest.raises(policy.RuleError):
        spray_control_flow.open_spray(
            conn, TANNER, spray_code="SPY-JIA-DUP-01", valve_code=TRUE_VALVE
        )
    assert conn.execute(
        "SELECT COUNT(*) FROM spray_records WHERE spray_code=?", ("SPY-JIA-DUP-01",)
    ).fetchone()[0] == 1
    conn.close()


# ---------------------------------------------------------------------------
# 3. 取舍段写死：本案只走甲，禁止两路并用（不得出现影子喷淋匣落库路径）
# ---------------------------------------------------------------------------

def test_f06_choice_locked_to_path_jia_no_shadow_box(tmp_path):
    assert getattr(spray_control_flow, "PATH_CHOICE", None) == "甲"
    conn = make_conn(tmp_path / "jia_choice.db")
    tables = {
        r[0]
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    # 甲路径只有正式喷淋区；乙路径的影子匣表不得被创建
    assert "spray_records" in tables
    assert "spray_shadow_box" not in tables
    assert "shadow_spray" not in tables
    # 锁争用服务必须提供题面争用键
    assert hasattr(mutex, "acquire_named")
    assert hasattr(mutex, "release_named")
    conn.close()
