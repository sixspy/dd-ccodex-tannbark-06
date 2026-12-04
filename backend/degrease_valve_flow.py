"""脱脂溶剂蒸汽阀位服务（tannbark-06）。

主链路：**脱脂溶剂蒸汽阀位假通禁开喷淋**。

本服务是闸口的「阀位这一端」，职责：
  1. 装载事故夹具「阀位假通却开喷淋」（fixtures/tb_f06_valve_spray.json），
     夹具与事故指纹「己班蒸汽阀位假通却开脱脂喷淋」同窗对读；
  2. 维护蒸汽阀台账与阀位回执台账——上报阀位（reported_state）与
     真通核验结论（verified_state）分列，「假通」即上报『通』而核验不通过；
  3. 提供 ``verify_true_connect``：开喷淋前核验最新回执为『真通』，
     且回执时间与喷淋戳落在同一同窗（policy.VALVE_SPRAY_WINDOW_SEC）；
  4. 产出脱脂页/阀位页读模型 ``valve_gate_view`` / ``overview``，
     闸门字段全部由服务端计算，页面不得自行把假通刷成可喷绿。

注意：本模块只做阀位核验与读模型；正式喷淋写入在
``backend/spray_control_flow.py``，本案落库口径择甲（同事务）。
"""
from __future__ import annotations

import json
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from backend import policy

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_PATH = ROOT / "fixtures" / "tb_f06_valve_spray.json"


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _parse_ts(value: str) -> datetime:
    return datetime.fromisoformat(value)


def load_fixture_file(path: Path | None = None) -> dict[str, Any]:
    return json.loads((path or FIXTURE_PATH).read_text(encoding="utf-8"))


def ensure_fixture(conn: sqlite3.Connection, raw: dict[str, Any] | None = None) -> dict[str, Any]:
    """幂等装载 f06 夹具：阀台账 + 首条回执。重复调用不产生重复行。"""
    fx = raw if raw is not None else load_fixture_file()
    fixture_code = fx.get("fixture_code", "TB-F06-FIXTURE")
    for v in fx.get("valves", []):
        conn.execute(
            """
            INSERT OR IGNORE INTO degrease_valves
              (valve_code, valve_name, station, tank_label, shift_name, lock_key,
               probe_reported, probe_verified, probe_note, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                v["valve_code"],
                v.get("valve_name", ""),
                v.get("station", ""),
                v.get("tank_label", ""),
                v.get("shift", ""),
                fx.get("lock_key", policy.VALVE_SPRAY_LOCK_KEY),
                v.get("reported_state", "通"),
                v.get("verified_state", "假通"),
                v.get("verification_note", ""),
                _now(),
            ),
        )
        exists = conn.execute(
            "SELECT 1 FROM valve_receipts WHERE receipt_code=?",
            (v.get("receipt_code"),),
        ).fetchone()
        if not exists and v.get("receipt_code"):
            conn.execute(
                """
                INSERT INTO valve_receipts
                  (receipt_code, valve_code, reported_state, reported_open, feedback_source,
                   verified_state, verified_true, verify_note, receipted_at, verifier, fixture_code)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    v["receipt_code"],
                    v["valve_code"],
                    v.get("reported_state", "通"),
                    1 if v.get("reported_open", True) else 0,
                    v.get("feedback_source", ""),
                    v.get("verified_state", "假通"),
                    1 if v.get("verified_true") else 0,
                    v.get("verification_note", ""),
                    _now(),
                    "夹具·阀位服务",
                    fixture_code,
                ),
            )
    conn.commit()
    return fx


def get_valve(conn: sqlite3.Connection, valve_code: str) -> sqlite3.Row:
    valve_code = (valve_code or "").strip()
    row = conn.execute(
        "SELECT * FROM degrease_valves WHERE valve_code=?", (valve_code,)
    ).fetchone()
    if not row:
        raise policy.RuleError(f"脱脂溶剂蒸汽阀不存在：{valve_code}")
    return row


def latest_receipt(conn: sqlite3.Connection, valve_code: str) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT * FROM valve_receipts
        WHERE valve_code=? ORDER BY id DESC LIMIT 1
        """,
        ((valve_code or "").strip(),),
    ).fetchone()


def record_receipt(
    conn: sqlite3.Connection,
    valve_code: str,
    *,
    reported_state: str = "通",
    verified_state: str = "真通",
    verified_true: bool = True,
    note: str = "",
    receipt_code: str | None = None,
    at: str | None = None,
    verifier: str = "阀位服务",
    commit: bool = True,
) -> dict[str, Any]:
    """登记一条阀位回执（探针核验/测试造数共用）。"""
    valve = get_valve(conn, valve_code)
    code = receipt_code or f"RCP-{valve_code}-{secrets.token_hex(6)}"
    if conn.execute("SELECT 1 FROM valve_receipts WHERE receipt_code=?", (code,)).fetchone():
        raise policy.RuleError(f"阀位回执单号重复：{code}")
    ts = at or _now()
    conn.execute(
        """
        INSERT INTO valve_receipts
          (receipt_code, valve_code, reported_state, reported_open, feedback_source,
           verified_state, verified_true, verify_note, receipted_at, verifier, fixture_code)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            code,
            valve["valve_code"],
            reported_state,
            1 if reported_state == "通" else 0,
            "阀位反馈触点（限位开关）",
            verified_state,
            1 if verified_true else 0,
            note or "",
            ts,
            verifier,
            "",
        ),
    )
    if commit:
        conn.commit()
    row = conn.execute("SELECT * FROM valve_receipts WHERE receipt_code=?", (code,)).fetchone()
    return dict(row)


def probe_valve(conn: sqlite3.Connection, user: dict, valve_code: str) -> dict[str, Any]:
    """现场核验阀位：按阀台账记录的反馈/实情生成一条新回执。

    事故阀 VLV-DEG-JI-06 的探针结论恒为『假通』（反馈触点吸合但阀杆未到位），
    因此阀位页每次核验都会把假通如实亮出，而不是刷成绿。
    """
    valve = get_valve(conn, valve_code)
    receipt = record_receipt(
        conn,
        valve["valve_code"],
        reported_state=valve["probe_reported"],
        verified_state=valve["probe_verified"],
        verified_true=valve["probe_verified"] == "真通",
        note=valve["probe_note"],
        verifier=f"阀位核验·{user.get('display_name', user.get('username', '工段长'))}",
    )
    return {"item": receipt, "valve": valve_gate_view(conn, valve, receipt)}


def verify_true_connect(
    conn: sqlite3.Connection,
    valve_code: str,
    *,
    stamp: str | None = None,
    window_sec: int = policy.VALVE_SPRAY_WINDOW_SEC,
) -> sqlite3.Row:
    """开喷淋前的阀位闸口：最新回执必须真通且与喷淋戳同窗。

    失败一律抛 ``policy.RuleError``（由喷淋服务在同一事务内触发回滚）。
    """
    valve = get_valve(conn, valve_code)
    receipt = latest_receipt(conn, valve["valve_code"])
    if receipt is None:
        raise policy.RuleError(
            f"{policy.F06_MAIN_LINK}：阀位 {valve['valve_code']} 无任何阀位回执，禁止开启脱脂喷淋"
        )
    if not int(receipt["verified_true"]) or receipt["verified_state"] != "真通":
        raise policy.RuleError(
            f"{policy.F06_MAIN_LINK}：阀位 {valve['valve_code']} 最新回执 "
            f"{receipt['receipt_code']} 上报『{receipt['reported_state']}』但真通核验为"
            f"『{receipt['verified_state']}』（{receipt['verify_note']}），禁开喷淋"
        )
    spray_ts = _parse_ts(stamp) if stamp else datetime.now(timezone.utc)
    receipt_ts = _parse_ts(receipt["receipted_at"])
    delta = abs((spray_ts - receipt_ts).total_seconds())
    if delta > window_sec:
        raise policy.RuleError(
            f"{policy.F06_MAIN_LINK}：阀位真通回执 {receipt['receipt_code']} 与喷淋戳未同窗"
            f"（相差 {delta:.0f}s > 窗口 {window_sec}s），须重新核验阀位后再开喷淋"
        )
    return receipt


def valve_gate_view(
    conn: sqlite3.Connection,
    valve: sqlite3.Row | dict[str, Any] | str,
    receipt: sqlite3.Row | dict[str, Any] | None = None,
    *,
    stamp: str | None = None,
    window_sec: int = policy.VALVE_SPRAY_WINDOW_SEC,
) -> dict[str, Any]:
    """组装页面/接口共用的闸门读模型。tone 与 spray_allowed 只由核验事实计算。"""
    if isinstance(valve, str):
        valve_row = get_valve(conn, valve)
    elif isinstance(valve, sqlite3.Row):
        valve_row = valve
    else:
        valve_row = valve
    if receipt is None:
        receipt = latest_receipt(conn, valve_row["valve_code"])

    base: dict[str, Any] = {
        "valve_code": valve_row["valve_code"],
        "valve_name": valve_row["valve_name"] if "valve_name" in valve_row.keys() else "",
        "station": valve_row["station"] if "station" in valve_row.keys() else "",
        "tank_label": valve_row["tank_label"] if "tank_label" in valve_row.keys() else "",
        "shift_name": valve_row["shift_name"] if "shift_name" in valve_row.keys() else "",
        "lock_key": valve_row["lock_key"] if "lock_key" in valve_row.keys() else policy.VALVE_SPRAY_LOCK_KEY,
        "window_seconds": window_sec,
        "receipt_code": "",
        "reported_state": "",
        "reported_open": 0,
        "verified_state": "",
        "connect_verified": False,
        "fresh": False,
        "receipted_at": "",
        "window_delta_sec": None,
        "gate_tone": "bad",
        "spray_allowed": False,
        "gate_reason": "无阀位回执，禁开喷淋",
        "verify_note": "",
    }
    if receipt is not None:
        r = dict(receipt) if not isinstance(receipt, dict) else receipt
        spray_ts = _parse_ts(stamp) if stamp else datetime.now(timezone.utc)
        try:
            delta = abs((spray_ts - _parse_ts(r["receipted_at"])).total_seconds())
        except Exception:
            delta = None
        verified = bool(int(r.get("verified_true", 0))) and r.get("verified_state") == "真通"
        fresh = delta is not None and delta <= window_sec
        base.update(
            {
                "receipt_code": r.get("receipt_code", ""),
                "reported_state": r.get("reported_state", ""),
                "reported_open": int(r.get("reported_open", 0) or 0),
                "verified_state": r.get("verified_state", ""),
                "connect_verified": verified,
                "fresh": fresh,
                "receipted_at": r.get("receipted_at", ""),
                "window_delta_sec": round(delta, 1) if delta is not None else None,
                "verify_note": r.get("verify_note", ""),
            }
        )
        if not verified:
            base["gate_tone"] = "bad"
            base["spray_allowed"] = False
            base["gate_reason"] = (
                f"{policy.F06_MAIN_LINK}：回执上报『{base['reported_state']}』，"
                f"真通核验为『{base['verified_state']}』（{base['verify_note']}）"
            )
        elif not fresh:
            base["gate_tone"] = "warn"
            base["spray_allowed"] = False
            base["gate_reason"] = (
                f"真通回执与喷淋戳超出同窗窗口（Δ={base['window_delta_sec']}s），须重新核验"
            )
        else:
            base["gate_tone"] = "good"
            base["spray_allowed"] = True
            base["gate_reason"] = "阀位真通回执与喷淋戳同窗，允许开脱脂喷淋"
    return base


def list_valve_views(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM degrease_valves ORDER BY id").fetchall()
    return [valve_gate_view(conn, row) for row in rows]


def list_receipts(conn: sqlite3.Connection, valve_code: str) -> list[dict[str, Any]]:
    get_valve(conn, valve_code)
    rows = conn.execute(
        "SELECT * FROM valve_receipts WHERE valve_code=? ORDER BY id DESC",
        ((valve_code or "").strip(),),
    ).fetchall()
    return [dict(r) for r in rows]


def valve_detail(conn: sqlite3.Connection, valve_code: str) -> dict[str, Any]:
    view = valve_gate_view(conn, valve_code)
    return {"valve": view, "receipts": list_receipts(conn, valve_code)}


def list_spray_records(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM spray_records ORDER BY id DESC"
    ).fetchall()
    return [dict(r) for r in rows]


def overview(conn: sqlite3.Connection) -> dict[str, Any]:
    from backend import mutex

    fx = load_fixture_file() if FIXTURE_PATH.is_file() else {}
    lock = mutex.get_named_lock(conn, policy.VALVE_SPRAY_LOCK_KEY)
    return {
        "task": {
            "task_id": policy.F06_TASK_ID,
            "name": policy.F06_FIXTURE_NAME,
            "incident_fingerprint": policy.F06_INCIDENT_FINGERPRINT,
            "main_link": policy.F06_MAIN_LINK,
            "path_choice": policy.F06_PATH_CHOICE,
            "window_seconds": policy.VALVE_SPRAY_WINDOW_SEC,
            "fixture_code": fx.get("fixture_code", ""),
        },
        "lock": lock or {"lock_key": policy.VALVE_SPRAY_LOCK_KEY, "holder": None, "acquired_at": ""},
        "valves": list_valve_views(conn),
        "sprays": list_spray_records(conn),
    }
