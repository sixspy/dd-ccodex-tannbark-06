"""tannbark-06 · 乙面（页面幻影假绿）红测/回归：

交接第二联乙侧抄录：「脱脂页把假通刷成可喷假绿」——
修复前的典型事故表象是：后端回执已是「假通」，脱脂页却按上报值「通」
把阀门刷成可喷的绿色，诱导工段长开喷淋。

本文件分三层断言这一面，且与甲路径落库测试分治：
  1. 读模型 /api/degrease/overview 必须给出可断言的闸门字段
     （connect_verified=False / spray_allowed=False / gate_tone='bad'）；
  2. 脱脂页 frontend/js/views/degrease.js 必须绑定服务端闸门字段，
     开喷按钮在 spray_allowed=false 时禁用，状态色由核验结论驱动；
  3. 阀位页必须通读回执台账（而非总览步进），总览页只作收工核销。

注意：本案落库口径择甲（见 tb_f06_valve_spray.py），本文件守的是
「页面不得制造假绿」这一呈现面，不启用乙路径影子喷淋匣。
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from tests.tb_f06_support import (
    INCIDENT_VALVE,
    LOCK_KEY,
    YI_COPY,
    ROOT,
    login,
)

pytestmark = pytest.mark.tb_f06

DEGREASE_JS = ROOT / "frontend" / "js" / "views" / "degrease.js"
VALVE_JS = ROOT / "frontend" / "js" / "views" / "valve.js"
VATS_JS = ROOT / "frontend" / "js" / "views" / "vats.js"
DASHBOARD_JS = ROOT / "frontend" / "js" / "views" / "dashboard.js"
APP_JS = ROOT / "frontend" / "js" / "app.js"
INDEX_HTML = ROOT / "frontend" / "index.html"


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def test_f06_mirage_copy_string_locked():
    assert YI_COPY == "脱脂页把假通刷成可喷假绿"


# ---------------------------------------------------------------------------
# 1. 读模型：假通阀的闸门字段必须是红/禁喷，不得给页面任何刷绿依据
# ---------------------------------------------------------------------------

def test_f06_mirage_overview_payload_does_not_paint_fake_green(client):
    headers = login(client)
    r = client.get("/api/degrease/overview", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()

    assert body["task"]["name"] == "阀位假通却开喷淋"
    assert body["task"]["incident_fingerprint"] == "己班蒸汽阀位假通却开脱脂喷淋"
    assert body["lock"]["lock_key"] == LOCK_KEY

    by_code = {v["valve_code"]: v for v in body["valves"]}
    fake = by_code[INCIDENT_VALVE]

    # 上报层确实是「通」——事故的迷惑性正在于此
    assert fake["reported_state"] == "通"
    # 但核验层必须识破假通
    assert fake["verified_state"] == "假通"
    assert fake["connect_verified"] is False
    assert fake["spray_allowed"] is False
    assert fake["gate_tone"] == "bad"
    assert "假通" in fake["gate_reason"]
    assert "禁开喷淋" in fake["gate_reason"] or "禁止" in fake["gate_reason"]
    # 读模型不得携带任何可被前端当作绿色放行的字段
    assert fake.get("verdict") != "可喷"
    assert fake.get("green") is not True

    # 真通阀才允许 spray_allowed / good
    true_v = by_code["VLV-DEG-JI-07"]
    assert true_v["connect_verified"] is True
    assert true_v["spray_allowed"] is True
    assert true_v["gate_tone"] == "good"


def test_f06_mirage_valve_detail_receipt_ledger_exposes_fake(client):
    headers = login(client)
    r = client.get(f"/api/degrease/valves/{INCIDENT_VALVE}", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["valve"]["verified_state"] == "假通"
    receipts = body["receipts"]
    assert receipts, "阀位页必须能读到回执台账，不能只有当前角标"
    latest = receipts[0]
    assert latest["verified_true"] == 0
    assert latest["reported_state"] == "通"


# ---------------------------------------------------------------------------
# 2. 脱脂页源码：闸门由服务端字段驱动，禁止把假通硬编码成可喷绿
# ---------------------------------------------------------------------------

def test_f06_mirage_degrease_page_binds_server_gate():
    assert DEGREASE_JS.is_file(), "脱脂页 frontend/js/views/degrease.js 缺失"
    src = _read(DEGREASE_JS)

    # 必须调用 f06 读模型与受控开喷接口
    assert "degreaseOverview" in src
    assert "degreaseOpenSpray" in src
    # 必须绑定核验/放行字段
    assert "spray_allowed" in src
    assert "connect_verified" in src
    assert "gate_tone" in src
    # 必须显式呈现主链路口径与夹具/指纹，而不是只改角标
    assert "脱脂溶剂蒸汽阀位假通禁开喷淋" in src
    assert "阀位假通却开喷淋" in src
    assert "假通" in src
    # 开喷按钮必须受服务端闸门禁用（不得无条件可点）
    assert ":disabled" in src and "spray_allowed" in src
    # 状态色必须由核验结论绑定，而非写死 ok 绿
    assert ":class" in src
    # 页面不得硬编码事故阀号充当演示数据（一切以读模型为准）
    assert INCIDENT_VALVE not in src
    # 不得出现影子匣/升正之类乙路径 UI 混用
    assert "shadow" not in src.lower() and "影子喷淋匣" not in src


def test_f06_mirage_degrease_page_shows_formal_spray_ledger():
    src = _read(DEGREASE_JS)
    assert "spray_records" in src or "sprays" in src or "正式喷淋" in src
    assert "spray_code" in src and "opened_at" in src


# ---------------------------------------------------------------------------
# 3. 阀位页通读回执；页序接线：脱脂页起手，阀位页再核
# ---------------------------------------------------------------------------

def test_f06_mirage_valve_page_reads_receipts_and_lock():
    assert VALVE_JS.is_file(), "阀位页 frontend/js/views/valve.js 缺失"
    src = _read(VALVE_JS)
    assert "degreaseValveDetail" in src or "valveDetail" in src
    assert "receipts" in src
    assert "阀位喷淋锁" in src or "lock" in src
    assert "假通" in src
    assert "真通" in src
    assert "probe" in src.lower() or "核验" in src
    # 阀位页必须直接展示同窗判定
    assert "同窗" in src or "window" in src.lower()


def test_f06_mirage_pages_registered_in_shell_and_index():
    html = _read(INDEX_HTML)
    assert "js/views/degrease.js" in html
    assert "js/views/valve.js" in html
    assert "js/views/vats.js" in html

    app = _read(APP_JS)
    assert "ViewDegrease" in app
    assert "ViewValve" in app
    assert "ViewVats" in app
    assert "脱脂页" in app
    assert "阀位页" in app
    assert "鞣槽页" in app
    # 页序：脱脂页在阀位页之前注册/出现（脱脂页起手再核阀位页）
    assert app.index("degrease") < app.index("valve")


# ---------------------------------------------------------------------------
# 4. 五页分工：总览页仅作收工核销，主闸仍是脱脂页 + 链路
# ---------------------------------------------------------------------------

def test_f06_mirage_dashboard_is_closing_check_only():
    assert DASHBOARD_JS.is_file()
    src = _read(DASHBOARD_JS)
    assert "收工核销" in src
    assert "degreaseOverview" in src
    # 总览页不得承载开喷闸门动作（禁止用总览步进代替阀位通读）
    assert "degreaseOpenSpray" not in src
    # 鞣槽页存在且读现网鞣槽台账
    assert VATS_JS.is_file()
    vats = _read(VATS_JS)
    assert "BarkApi.vats" in vats
    assert "鞣槽" in vats


# ---------------------------------------------------------------------------
# 5. 前端脚本语法自检（有 node 时）
# ---------------------------------------------------------------------------

@pytest.mark.skipif(shutil.which("node") is None, reason="环境无 node，跳过 JS 语法检查")
@pytest.mark.parametrize(
    "rel",
    [
        "frontend/js/api.js",
        "frontend/js/app.js",
        "frontend/js/views/degrease.js",
        "frontend/js/views/valve.js",
        "frontend/js/views/vats.js",
        "frontend/js/views/dashboard.js",
    ],
)
def test_f06_mirage_frontend_js_syntax(rel):
    p = ROOT / rel
    assert p.is_file()
    proc = subprocess.run(
        ["node", "--check", str(p)], capture_output=True, text=True, timeout=30
    )
    assert proc.returncode == 0, f"{rel} 语法错误:\n{proc.stderr}"
