"""实体级互斥，防止并发结批与重复扣面积。"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone


class LockBusyError(Exception):
    """命名争用锁被占用（阀位喷淋锁双成禁止）。HTTP 层映射 409。"""


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def acquire(conn: sqlite3.Connection, kind: str, ref_id: int, holder: str, ttl_sec: int = 900) -> None:
    kind = kind.strip()
    conn.execute(
        """
        INSERT INTO mutex_locks (kind, ref_id, holder, acquired_at)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(kind, ref_id) DO UPDATE SET
          holder=excluded.holder,
          acquired_at=excluded.acquired_at
        WHERE mutex_locks.holder = excluded.holder
        """,
        (kind, ref_id, holder, _now()),
    )
    row = conn.execute(
        "SELECT holder FROM mutex_locks WHERE kind=? AND ref_id=?",
        (kind, ref_id),
    ).fetchone()
    if row and row["holder"] != holder:
        raise PermissionError(f"资源被 {row['holder']} 占用")
    conn.commit()


def release(conn: sqlite3.Connection, kind: str, ref_id: int, holder: str) -> None:
    conn.execute(
        "DELETE FROM mutex_locks WHERE kind=? AND ref_id=? AND holder=?",
        (kind, ref_id, holder),
    )
    conn.commit()


def list_locks(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT id, kind, ref_id, holder, acquired_at FROM mutex_locks ORDER BY acquired_at DESC"
    ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# tannbark-06 争用段：命名锁「阀位喷淋锁」
# 以 named_locks.lock_key 为主键做原子 INSERT：
# 两个并发请求只有一个能插入成功，另一个收到 LockBusyError，
# 从根上禁止「阀位喷淋锁双成」。
# ---------------------------------------------------------------------------

def acquire_named(conn: sqlite3.Connection, key: str, holder: str) -> None:
    key = (key or "").strip()
    holder = (holder or "").strip()
    if not key:
        raise ValueError("争用键不能为空")
    if not holder:
        raise ValueError("锁持有者不能为空")
    # 锁认领必须快速失败：并发认领者要么撞 lock_key 主键（IntegrityError），
    # 要么在持有者临界区的写锁上立即得到 SQLITE_BUSY。若在此等待 busy_timeout，
    # 排队的认领者可能拖到持有者 finally 删行释放之后才拿到写锁，主键冲突
    # 不再触发，退化成「排队双成」。故认领语句临时把 busy_timeout 置 0，
    # 结束后恢复连接原值（该连接后续业务事务仍保留原忙等策略）。
    try:
        old_timeout = int(conn.execute("PRAGMA busy_timeout").fetchone()[0] or 0)
    except Exception:
        old_timeout = 0
    conn.execute("PRAGMA busy_timeout=0")
    try:
        conn.execute(
            "INSERT INTO named_locks (lock_key, holder, acquired_at) VALUES (?, ?, ?)",
            (key, holder, _now()),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        row = conn.execute(
            "SELECT holder, acquired_at FROM named_locks WHERE lock_key=?", (key,)
        ).fetchone()
        who = row["holder"] if row else "他人"
        raise LockBusyError(
            f"争用键「{key}」已被 {who} 持有，并发喷淋请求须串行，阀位喷淋锁双成禁止"
        ) from exc
    except sqlite3.OperationalError as exc:  # database is locked：对方正在临界区写
        conn.rollback()
        raise LockBusyError(
            f"争用键「{key}」正被并发请求占用（写锁忙），阀位喷淋锁双成禁止，请串行重试"
        ) from exc
    finally:
        try:
            conn.execute(f"PRAGMA busy_timeout={old_timeout}")
        except Exception:
            pass


def release_named(conn: sqlite3.Connection, key: str, holder: str) -> None:
    conn.execute(
        "DELETE FROM named_locks WHERE lock_key=? AND holder=?",
        ((key or "").strip(), (holder or "").strip()),
    )
    conn.commit()


def get_named_lock(conn: sqlite3.Connection, key: str) -> dict | None:
    row = conn.execute(
        "SELECT lock_key, holder, acquired_at FROM named_locks WHERE lock_key=?",
        ((key or "").strip(),),
    ).fetchone()
    return dict(row) if row else None


def list_named_locks(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT lock_key, holder, acquired_at FROM named_locks ORDER BY acquired_at DESC"
    ).fetchall()
    return [dict(r) for r in rows]