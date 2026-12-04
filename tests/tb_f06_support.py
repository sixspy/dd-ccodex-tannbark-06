"""tb_f06（tannbark-06）测试支撑。

唯一事故夹具：``fixtures/tb_f06_valve_spray.json``
名称「阀位假通却开喷淋」，事故指纹「己班蒸汽阀位假通却开脱脂喷淋」。

本模块只提供隔离库、夹具装载与客户端装配；不含任何被测业务实现，
保证三条红测在源码缺失时按预期红（ModuleNotFoundError / 404 / 断言失败）。
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_PATH = ROOT / "fixtures" / "tb_f06_valve_spray.json"

# 交接第二联三分屏抄录串（与题面逐字一致）
JIA_COPY = "假通仍增正式喷淋行"
YI_COPY = "脱脂页把假通刷成可喷假绿"
RACE_COPY = "阀位喷淋锁双成"

FIXTURE_NAME = "阀位假通却开喷淋"
INCIDENT_FINGERPRINT = "己班蒸汽阀位假通却开脱脂喷淋"
MAIN_LINK = "脱脂溶剂蒸汽阀位假通禁开喷淋"
LOCK_KEY = "阀位喷淋锁"

INCIDENT_VALVE = "VLV-DEG-JI-06"
TRUE_VALVE = "VLV-DEG-JI-07"
RACE_VALVE = "VLV-DEG-RACE-01"
INCIDENT_SPRAY = "SPY-JI06-INCIDENT-01"


def load_fixture() -> dict[str, Any]:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def incident_valve(fx: dict[str, Any] | None = None) -> dict[str, Any]:
    fx = fx or load_fixture()
    code = fx["spray_attempt"]["valve_code"]
    return next(v for v in fx["valves"] if v["valve_code"] == code)


def make_conn(db_path: Path | None = None, tag: str = "tb_f06"):
    """建隔离库、建表、导现网种子（工号口令不动）并装载 f06 夹具。"""
    from backend import store
    from backend import degrease_valve_flow as valve_svc

    if db_path is None:
        d = Path(tempfile.mkdtemp(prefix="tb_f06_"))
        db_path = d / f"{tag}.db"
    conn = store.connect(db_path)
    store.bootstrap(conn)
    valve_svc.ensure_fixture(conn)
    return conn


@pytest.fixture
def fx() -> dict[str, Any]:
    return load_fixture()


@pytest.fixture
def conn(tmp_path):
    c = make_conn(tmp_path / "tb_f06.db")
    yield c
    c.close()


@pytest.fixture
def client(conn, monkeypatch):
    """TestClient 走隔离连接：把 app.conn 替换为夹具库连接，绝不触碰 data/tannbark.db。"""
    import app as app_mod

    monkeypatch.setattr(app_mod, "conn", lambda: conn)
    with TestClient(app_mod.app) as c:
        yield c


def login(client: TestClient, username: str = "tanner", password: str = "bark-demo") -> dict[str, str]:
    r = client.post("/api/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"X-Token": r.json()["token"]}


def node_available() -> bool:
    import shutil

    return shutil.which("node") is not None
