"""脱脂喷淋控制服务（tannbark-06）。

本案落库正确性口径**择甲，写死，禁止两路并用**：

  甲路径：阀位真通核验与正式喷淋写入捆进**同一个数据库事务**
          （``BEGIN IMMEDIATE`` → ``verify_true_connect`` → INSERT
           ``spray_records``(zone='formal') → commit）。
          阀位假通 / 回执与喷淋戳不同窗 / 单号冲突等任一失败，
          ``rollback`` 后正式喷淋区不增行。

  乙路径（先写影子喷淋匣、正式栏升正前保持原样、服务端原子迁入）
  **本案不启用**：不创建任何 shadow 表或迁入接口。

并发面另起：进入事务前先以争用键「阀位喷淋锁」做原子命名锁获取
（``mutex.acquire_named``），保证同一阀位喷淋闸口的双请求不可能双成；
锁在请求结束（成功或失败）后于 finally 释放。

两端闸口联改要求：本服务与 ``degrease_valve_flow`` 共同构成闸口——
阀位服务出具/核验真通回执，喷淋服务在同事务内消费该回执并落正式行，
任何一端缺失都不得开喷。
"""
from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

from backend import degrease_valve_flow as valve_svc
from backend import identity, mutex, policy

# 取舍段：本案只走甲
PATH_CHOICE = policy.F06_PATH_CHOICE  # "甲"


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def open_spray(
    conn: sqlite3.Connection,
    user: dict[str, Any],
    *,
    spray_code: str,
    valve_code: str,
    note: str = "",
) -> dict[str, Any]:
    """开启脱脂喷淋（甲路径受控写）。

    成功返回 ``{"item": 正式喷淋行, "valve": 闸门读模型, "lock_key", "path"}``；
    阀位假通/不同窗/单号冲突抛 ``policy.RuleError``（HTTP 400）；
    锁争用失败抛 ``mutex.LockBusyError``（HTTP 409）。
    """
    spray_code = policy.require_text(spray_code, "喷淋单号")
    valve_code = policy.require_text(valve_code, "蒸汽阀位编号")

    if conn.execute(
        "SELECT 1 FROM spray_records WHERE spray_code=?", (spray_code,)
    ).fetchone():
        raise policy.RuleError(f"脱脂喷淋单号重复：{spray_code}")

    holder = f"{user.get('username', 'unknown')}#{uuid.uuid4().hex[:8]}"
    lock_key = policy.VALVE_SPRAY_LOCK_KEY

    # 争用段：原子命名锁。双请求在此被唯一键裁决，败者直接 LockBusyError。
    mutex.acquire_named(conn, lock_key, holder)
    try:
        # 甲路径：核验与正式写入同事务（IMMEDIATE 先取写锁，串行化闸口）
        conn.execute("BEGIN IMMEDIATE")
        stamp = _now()

        # 闸口阀位端：最新回执必须真通且与喷淋戳同窗，否则 RuleError → 回滚
        receipt = valve_svc.verify_true_connect(conn, valve_code, stamp=stamp)
        valve = valve_svc.get_valve(conn, valve_code)
        delta = abs(
            (
                datetime.fromisoformat(stamp)
                - datetime.fromisoformat(receipt["receipted_at"])
            ).total_seconds()
        )

        conn.execute(
            """
            INSERT INTO spray_records
              (spray_code, valve_code, receipt_code, station, zone, status,
               operator, opened_at, window_delta_sec, lock_holder, path_choice, note)
            VALUES (?, ?, ?, ?, 'formal', '已开', ?, ?, ?, ?, '甲', ?)
            """,
            (
                spray_code,
                valve["valve_code"],
                receipt["receipt_code"],
                valve["station"] if "station" in valve.keys() else "",
                user.get("display_name", user.get("username", "")),
                stamp,
                round(float(delta), 1),
                holder,
                note or "",
            ),
        )
        # 审计与正式行同一连接事务；identity.audit 内 commit 即整笔提交
        identity.audit(
            conn,
            user.get("username", "unknown"),
            "开脱脂喷淋(甲·正式行)",
            f"{spray_code} {valve['valve_code']} 回执{receipt['receipt_code']} Δ{delta:.0f}s",
        )

        row = conn.execute(
            "SELECT * FROM spray_records WHERE spray_code=?", (spray_code,)
        ).fetchone()
        return {
            "item": dict(row),
            "valve": valve_svc.valve_gate_view(conn, valve, receipt, stamp=stamp),
            "lock_key": lock_key,
            "path": PATH_CHOICE,
        }
    except sqlite3.IntegrityError as exc:
        # 并发下同单号等唯一冲突：整笔回滚，正式区不增行
        conn.rollback()
        raise policy.RuleError(f"脱脂喷淋写入冲突（单号可能重复）：{spray_code}") from exc
    except policy.RuleError:
        conn.rollback()
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        # 无论成败都释放本请求持有的「阀位喷淋锁」（仅删自己的持锁行）
        mutex.release_named(conn, lock_key, holder)


def list_spray_records(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return valve_svc.list_spray_records(conn)
