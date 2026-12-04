"""SQLite 连接、建表与种子导入。"""
from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "tannbark.db"
FIXTURES = ROOT / "fixtures" / "seed.json"


def db_path() -> Path:
    raw = os.environ.get("TANNBARK_DB") or os.environ.get("TANNBARE_DB")
    return Path(raw) if raw else DEFAULT_DB


def connect(path: Path | None = None) -> sqlite3.Connection:
    p = path or db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL UNIQUE,
  password TEXT NOT NULL,
  display_name TEXT NOT NULL,
  role TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
  token TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id),
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS hide_species (
  id INTEGER PRIMARY KEY,
  code TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  grain TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS tann_vats (
  id INTEGER PRIMARY KEY,
  vat_code TEXT NOT NULL UNIQUE,
  capacity_heads INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT '空闲',
  bath_temp_c REAL NOT NULL DEFAULT 25.0,
  note TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS hide_lots (
  id INTEGER PRIMARY KEY,
  lot_code TEXT NOT NULL UNIQUE,
  species_id INTEGER NOT NULL REFERENCES hide_species(id),
  supplier TEXT NOT NULL DEFAULT '',
  head_count INTEGER NOT NULL,
  gross_area_m2 REAL NOT NULL,
  remain_area_m2 REAL NOT NULL,
  grade_hint TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT '待入池',
  locked INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pool_entries (
  id INTEGER PRIMARY KEY,
  entry_code TEXT NOT NULL UNIQUE,
  lot_id INTEGER NOT NULL REFERENCES hide_lots(id),
  vat_id INTEGER NOT NULL REFERENCES tann_vats(id),
  soak_hours REAL NOT NULL DEFAULT 12,
  operator TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT '浸泡中',
  entered_at TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS pickle_runs (
  id INTEGER PRIMARY KEY,
  run_code TEXT NOT NULL UNIQUE,
  pool_id INTEGER NOT NULL REFERENCES pool_entries(id),
  target_ph REAL NOT NULL,
  status TEXT NOT NULL DEFAULT '测值中',
  closed INTEGER NOT NULL DEFAULT 0,
  operator TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  closed_at TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS pickle_readings (
  id INTEGER PRIMARY KEY,
  run_id INTEGER NOT NULL REFERENCES pickle_runs(id),
  seq INTEGER NOT NULL,
  ph_value REAL NOT NULL,
  acid_pct REAL NOT NULL DEFAULT 0,
  sampled_at TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT '人工',
  UNIQUE(run_id, seq)
);

CREATE TABLE IF NOT EXISTS liquor_recipes (
  id INTEGER PRIMARY KEY,
  recipe_code TEXT NOT NULL UNIQUE,
  tannin_pct REAL NOT NULL,
  salt_pct REAL NOT NULL,
  fatliquor_pct REAL NOT NULL,
  target_ph REAL NOT NULL,
  version INTEGER NOT NULL DEFAULT 1,
  sealed INTEGER NOT NULL DEFAULT 0,
  seal_ref TEXT NOT NULL DEFAULT '',
  sealed_at TEXT NOT NULL DEFAULT '',
  sealed_by TEXT NOT NULL DEFAULT '',
  author TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS liquor_seal_events (
  id INTEGER PRIMARY KEY,
  recipe_id INTEGER NOT NULL REFERENCES liquor_recipes(id),
  event_code TEXT NOT NULL UNIQUE,
  checksum TEXT NOT NULL,
  sealed_by TEXT NOT NULL,
  sealed_at TEXT NOT NULL,
  memo TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS tan_batches (
  id INTEGER PRIMARY KEY,
  batch_code TEXT NOT NULL UNIQUE,
  vat_id INTEGER NOT NULL REFERENCES tann_vats(id),
  recipe_id INTEGER NOT NULL REFERENCES liquor_recipes(id),
  pool_id INTEGER REFERENCES pool_entries(id),
  head_in INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT '鞣制中',
  formal_close INTEGER NOT NULL DEFAULT 0,
  close_mode TEXT NOT NULL DEFAULT '',
  operator TEXT NOT NULL DEFAULT '',
  started_at TEXT NOT NULL,
  closed_at TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS gauge_sessions (
  id INTEGER PRIMARY KEY,
  session_code TEXT NOT NULL UNIQUE,
  batch_id INTEGER NOT NULL REFERENCES tan_batches(id),
  sample_no TEXT NOT NULL,
  thick_mm REAL NOT NULL,
  pass_flag INTEGER NOT NULL DEFAULT 0,
  verdict TEXT NOT NULL DEFAULT '待判',
  inspector TEXT NOT NULL DEFAULT '',
  inspected_at TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS leather_bins (
  id INTEGER PRIMARY KEY,
  bin_code TEXT NOT NULL UNIQUE,
  aisle TEXT NOT NULL,
  tier TEXT NOT NULL,
  capacity_m2 REAL NOT NULL,
  used_m2 REAL NOT NULL DEFAULT 0,
  batch_id INTEGER REFERENCES tan_batches(id),
  status TEXT NOT NULL DEFAULT '空置',
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cut_ship_orders (
  id INTEGER PRIMARY KEY,
  order_code TEXT NOT NULL UNIQUE,
  bin_id INTEGER NOT NULL REFERENCES leather_bins(id),
  gauge_id INTEGER REFERENCES gauge_sessions(id),
  sample_m2 REAL NOT NULL,
  ship_to TEXT NOT NULL DEFAULT '',
  deduct_area INTEGER NOT NULL DEFAULT 1,
  status TEXT NOT NULL DEFAULT '草稿',
  created_at TEXT NOT NULL,
  shipped_at TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS hide_area_ledger (
  id INTEGER PRIMARY KEY,
  lot_id INTEGER NOT NULL REFERENCES hide_lots(id),
  ref_kind TEXT NOT NULL,
  ref_id INTEGER NOT NULL,
  delta_m2 REAL NOT NULL,
  balance_m2 REAL NOT NULL,
  logged_at TEXT NOT NULL,
  memo TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS mutex_locks (
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL,
  ref_id INTEGER NOT NULL,
  holder TEXT NOT NULL,
  acquired_at TEXT NOT NULL,
  UNIQUE(kind, ref_id)
);

-- tannbark-06：脱脂溶剂蒸汽阀位台账（阀位服务）
CREATE TABLE IF NOT EXISTS degrease_valves (
  id INTEGER PRIMARY KEY,
  valve_code TEXT NOT NULL UNIQUE,
  valve_name TEXT NOT NULL DEFAULT '',
  station TEXT NOT NULL DEFAULT '',
  tank_label TEXT NOT NULL DEFAULT '',
  shift_name TEXT NOT NULL DEFAULT '',
  lock_key TEXT NOT NULL DEFAULT '阀位喷淋锁',
  probe_reported TEXT NOT NULL DEFAULT '通',
  probe_verified TEXT NOT NULL DEFAULT '假通',
  probe_note TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);

-- 阀位回执台账：上报阀位（reported_*）与真通核验结论（verified_*）分列，
-- 「假通」即 reported=通 而 verified_true=0 的背离。
CREATE TABLE IF NOT EXISTS valve_receipts (
  id INTEGER PRIMARY KEY,
  receipt_code TEXT NOT NULL UNIQUE,
  valve_code TEXT NOT NULL,
  reported_state TEXT NOT NULL DEFAULT '通',
  reported_open INTEGER NOT NULL DEFAULT 1,
  feedback_source TEXT NOT NULL DEFAULT '',
  verified_state TEXT NOT NULL DEFAULT '假通',
  verified_true INTEGER NOT NULL DEFAULT 0,
  verify_note TEXT NOT NULL DEFAULT '',
  receipted_at TEXT NOT NULL,
  verifier TEXT NOT NULL DEFAULT '阀位服务',
  fixture_code TEXT NOT NULL DEFAULT ''
);

-- 正式喷淋行（甲路径落库边界）：阀位真通核验与本行写入同事务，
-- 核验失败/不同窗/争用失败一律回滚，本表不增行。zone 恒为 formal，
-- 本案不设影子喷淋匣（乙路径），禁止两路并用。
CREATE TABLE IF NOT EXISTS spray_records (
  id INTEGER PRIMARY KEY,
  spray_code TEXT NOT NULL UNIQUE,
  valve_code TEXT NOT NULL,
  receipt_code TEXT NOT NULL DEFAULT '',
  station TEXT NOT NULL DEFAULT '',
  zone TEXT NOT NULL DEFAULT 'formal',
  status TEXT NOT NULL DEFAULT '已开',
  operator TEXT NOT NULL DEFAULT '',
  opened_at TEXT NOT NULL,
  window_delta_sec REAL NOT NULL DEFAULT 0,
  lock_holder TEXT NOT NULL DEFAULT '',
  path_choice TEXT NOT NULL DEFAULT '甲',
  note TEXT NOT NULL DEFAULT ''
);

-- 命名争用锁：争用键「阀位喷淋锁」主键，原子 INSERT 即获锁，
-- 唯一键保证双请求不可能同时持锁（阀位喷淋锁双成禁止）。
CREATE TABLE IF NOT EXISTS named_locks (
  lock_key TEXT PRIMARY KEY,
  holder TEXT NOT NULL,
  acquired_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY,
  actor TEXT NOT NULL,
  action TEXT NOT NULL,
  detail TEXT NOT NULL DEFAULT '',
  logged_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS meta_flags (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
"""


def _execmany(conn: sqlite3.Connection, sql: str, rows: Iterable[Iterable[Any]]) -> None:
    conn.executemany(sql, list(rows))
    conn.commit()


def _insert_ignore(conn: sqlite3.Connection, table: str, rows: list[list[Any]]) -> None:
    if not rows:
        return
    cols = len(rows[0])
    placeholders = ",".join("?" * cols)
    conn.executemany(
        f"INSERT OR IGNORE INTO {table} VALUES ({placeholders})",
        rows,
    )
    conn.commit()


def load_seed(conn: sqlite3.Connection) -> None:
    if not FIXTURES.is_file():
        return
    raw = json.loads(FIXTURES.read_text(encoding="utf-8"))
    mapping = {
        "users": "users",
        "hide_species": "hide_species",
        "tann_vats": "tann_vats",
        "hide_lots": "hide_lots",
        "pool_entries": "pool_entries",
        "pickle_runs": "pickle_runs",
        "pickle_readings": "pickle_readings",
        "liquor_recipes": "liquor_recipes",
        "liquor_seal_events": "liquor_seal_events",
        "tan_batches": "tan_batches",
        "gauge_sessions": "gauge_sessions",
        "leather_bins": "leather_bins",
        "cut_ship_orders": "cut_ship_orders",
        "hide_area_ledger": "hide_area_ledger",
    }
    for key, table in mapping.items():
        _insert_ignore(conn, table, raw.get(key, []))


def bootstrap(conn: sqlite3.Connection | None = None) -> sqlite3.Connection:
    own = conn is None
    c = conn or connect()
    c.executescript(SCHEMA)
    c.commit()
    n = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if n == 0:
        load_seed(c)
    c.execute(
        "INSERT OR REPLACE INTO meta_flags (key, value) VALUES ('schema_version', '1.0.0')"
    )
    c.commit()
    if own:
        return c
    return c


def stats(conn: sqlite3.Connection) -> dict[str, Any]:
    def cnt(tbl: str) -> int:
        return int(conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])

    sealed = conn.execute("SELECT COUNT(*) FROM liquor_recipes WHERE sealed=1").fetchone()[0]
    formal = conn.execute("SELECT COUNT(*) FROM tan_batches WHERE formal_close=1").fetchone()[0]
    pass_g = conn.execute("SELECT COUNT(*) FROM gauge_sessions WHERE pass_flag=1").fetchone()[0]
    spray_formal = conn.execute(
        "SELECT COUNT(*) FROM spray_records WHERE zone='formal'"
    ).fetchone()[0]
    valve_fake = conn.execute(
        """
        SELECT COUNT(*) FROM degrease_valves v
        JOIN valve_receipts r ON r.id = (
            SELECT id FROM valve_receipts WHERE valve_code=v.valve_code ORDER BY id DESC LIMIT 1
        )
        WHERE r.verified_true=0
        """
    ).fetchone()[0]
    return {
        "hide_lots": cnt("hide_lots"),
        "pools": cnt("pool_entries"),
        "pickle_runs": cnt("pickle_runs"),
        "liquor_recipes": cnt("liquor_recipes"),
        "sealed_recipes": int(sealed),
        "tan_batches": cnt("tan_batches"),
        "formal_batches": int(formal),
        "gauge_sessions": cnt("gauge_sessions"),
        "passed_gauge": int(pass_g),
        "bins": cnt("leather_bins"),
        "cut_orders": cnt("cut_ship_orders"),
        "degrease_valves": cnt("degrease_valves"),
        "spray_formal": int(spray_formal),
        "valve_false_connect": int(valve_fake),
    }