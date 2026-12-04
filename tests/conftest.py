"""tb_f06 共享 pytest 夹具：隔离库 + TestClient（绝不触碰 data/tannbark.db）。"""
from __future__ import annotations

import pytest

from tests.tb_f06_support import make_conn


@pytest.fixture
def fx():
    from tests.tb_f06_support import load_fixture

    return load_fixture()


@pytest.fixture
def conn(tmp_path):
    c = make_conn(tmp_path / "tb_f06.db")
    yield c
    c.close()


@pytest.fixture
def client(conn, monkeypatch):
    import app as app_mod
    from fastapi.testclient import TestClient

    monkeypatch.setattr(app_mod, "conn", lambda: conn)
    with TestClient(app_mod.app) as c:
        yield c
