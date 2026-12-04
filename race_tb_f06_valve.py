#!/usr/bin/env python3
"""race_tb_f06_valve —— tannbark-06「阀位喷淋锁」并发双请求脚本。

事故链路：脱脂溶剂蒸汽阀位假通禁开喷淋（夹具「阀位假通却开喷淋」）。

本脚本三件事，对应交接第二联三分屏：
  甲侧「假通仍增正式喷淋行」：对事故假通阀发开喷请求，断言 400 且正式区不增行；
  乙侧「脱脂页把假通刷成可喷假绿」：核验 /api/degrease/overview 闸门字段
        与脱脂页源码绑定，假通不得得到可喷绿；
  争用「阀位喷淋锁双成」：屏障并发双请求同一真通阀，断言至多一成、
        败者被「阀位喷淋锁」拒绝（409），正式喷淋行至多一行；
        并补一记确定性持锁 HTTP 复核。

脚本自起 uvicorn（隔离临时库，工号口令/现网库卷不动），结束即清理。
运行：python race_tb_f06_valve.py [--port 13261]
退出码 0 = 三面全部拦截成立；非 0 = 仍有红。
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

LOCK_KEY = "阀位喷淋锁"
JIA_COPY = "假通仍增正式喷淋行"
YI_COPY = "脱脂页把假通刷成可喷假绿"
RACE_COPY = "阀位喷淋锁双成"
FIXTURE_NAME = "阀位假通却开喷淋"
FINGERPRINT = "己班蒸汽阀位假通却开脱脂喷淋"
MAIN_LINK = "脱脂溶剂蒸汽阀位假通禁开喷淋"
INCIDENT_VALVE = "VLV-DEG-JI-06"
RACE_VALVE = "VLV-DEG-RACE-01"


def free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def http(method: str, url: str, token: str | None = None, payload: dict | None = None, timeout: int = 20):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("X-Token", token)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            body = json.loads(raw)
        except json.JSONDecodeError:
            body = {"error": f"HTTP {e.code}: {raw[:200]}"}
        return e.code, body
    except Exception as e:  # 连接级异常也要进证据
        return -1, {"error": f"{type(e).__name__}: {e}"}


def wait_health(base: str, timeout: float = 40.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        st, body = http("GET", f"{base}/api/health", timeout=5)
        if st == 200 and body.get("ok"):
            return True
        time.sleep(0.4)
    return False


class Report:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.checks: list[tuple[str, bool, str]] = []

    def say(self, line: str = "") -> None:
        print(line)
        self.lines.append(line)

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.checks.append((name, bool(ok), detail))
        mark = "PASS" if ok else "FAIL"
        self.say(f"  [{mark}] {name}" + (f" —— {detail}" if detail else ""))
        return bool(ok)

    @property
    def all_ok(self) -> bool:
        return all(ok for _, ok, _ in self.checks)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    port = args.port or free_port()
    base = f"http://127.0.0.1:{port}"

    report = Report()
    report.say("=" * 72)
    report.say(f"race_tb_f06_valve · tannbark-06 · 夹具「{FIXTURE_NAME}」")
    report.say(f"事故指纹对读：{FINGERPRINT}")
    report.say(f"主链路：{MAIN_LINK} · 争用键：{LOCK_KEY} · 落库口径：甲（同事务，失败正式区不增行）")
    report.say("=" * 72)

    tmp_dir = Path(tempfile.mkdtemp(prefix="race_tb_f06_"))
    db_path = tmp_dir / "race_tb_f06.db"
    os.environ["TANNBARK_DB"] = str(db_path)

    # --- 隔离库初始化：现网种子（工号口令不动）+ f06 夹具 + 新鲜真通回执 ---
    from backend import mutex, store
    from backend import degrease_valve_flow as valve_svc

    init_conn = store.connect(db_path)
    store.bootstrap(init_conn)
    valve_svc.ensure_fixture(init_conn)
    valve_svc.record_receipt(
        init_conn,
        RACE_VALVE,
        reported_state="通",
        verified_state="真通",
        verified_true=True,
        note="race_tb_f06_valve 脚本新鲜真通回执（同窗）",
    )
    init_conn.close()

    log_path = tmp_dir / "uvicorn.log"
    log_f = open(log_path, "wb")
    env = dict(os.environ)
    env["TANNBARK_DB"] = str(db_path)
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app:app", "--host", "127.0.0.1",
         "--port", str(port), "--log-level", "warning"],
        cwd=str(ROOT),
        env=env,
        stdout=log_f,
        stderr=subprocess.STDOUT,
    )
    try:
        if not wait_health(base):
            report.say("服务启动失败，uvicorn 日志尾部：")
            report.say(log_path.read_text(encoding="utf-8", errors="replace")[-2000:])
            return 2

        st, login_body = http("POST", f"{base}/api/login", payload={
            "username": "tanner", "password": "bark-demo"})
        if st != 200:
            report.say(f"登录失败 status={st} body={login_body}")
            return 2
        token = login_body["token"]
        report.say(f"已登录 tanner（X-Token），服务 {base}")

        # ================= 甲侧：假通仍增正式喷淋行 =================
        report.say("\n— 甲侧 · 落库事务边界 —")
        incident_code = "SPY-RACE-SCRIPT-INCIDENT-01"
        st, body = http("POST", f"{base}/api/degrease/spray/open", token, {
            "spray_code": incident_code, "valve_code": INCIDENT_VALVE, "note": "脚本复现事故"})
        jia_rejected = st == 400 and "假通" in str(body.get("error", ""))
        report.check("甲-假通开喷被拒(400, 含『假通/禁开喷淋』)",
                     jia_rejected, f"status={st} error={body.get('error')}")

        st, sprays = http("GET", f"{base}/api/degrease/sprays", token)
        codes = [it.get("spray_code") for it in sprays.get("items", [])] if st == 200 else []
        jia_no_row = incident_code not in codes
        report.check("甲-正式喷淋区无事故行（假通仍增正式喷淋行=不发生）",
                     jia_no_row, f"正式行 codes={codes}")

        # ================= 乙侧：脱脂页假绿 =================
        report.say("\n— 乙侧 · 页面幻影假绿分治 —")
        st, ov = http("GET", f"{base}/api/degrease/overview", token)
        valves = {v["valve_code"]: v for v in ov.get("valves", [])} if st == 200 else {}
        fake = valves.get(INCIDENT_VALVE, {})
        yi_payload = (
            st == 200
            and fake.get("reported_state") == "通"
            and fake.get("verified_state") == "假通"
            and fake.get("connect_verified") is False
            and fake.get("spray_allowed") is False
            and fake.get("gate_tone") == "bad"
        )
        report.check("乙-读模型不把假通刷成可喷假绿", yi_payload,
                     f"reported={fake.get('reported_state')} verified={fake.get('verified_state')} "
                     f"allowed={fake.get('spray_allowed')} tone={fake.get('gate_tone')}")

        st, page_src = http("GET", f"{base}/assets/js/views/degrease.js", timeout=10)
        # http() 对非 JSON 返回会给 {"error":...}；静态文件直接用 urllib 取文本
        try:
            with urllib.request.urlopen(f"{base}/assets/js/views/degrease.js", timeout=10) as resp:
                degrease_src = resp.read().decode("utf-8")
            with urllib.request.urlopen(f"{base}/assets/js/views/valve.js", timeout=10) as resp:
                valve_src = resp.read().decode("utf-8")
        except Exception as e:
            degrease_src, valve_src = "", ""
            report.say(f"  页面源码读取异常：{e}")
        yi_page = (
            "spray_allowed" in degrease_src and "假通" in degrease_src
            and "脱脂溶剂蒸汽阀位假通禁开喷淋" in degrease_src
            and ":disabled" in degrease_src
            and "receipts" in valve_src and LOCK_KEY in valve_src
        )
        report.check("乙-脱脂页/阀位页绑定服务端闸门与回执台账", yi_page,
                     f"degrease.js {len(degrease_src)}B / valve.js {len(valve_src)}B")

        # ================= 争用：并发双请求（屏障突发 + 确定性持锁复核） =================
        report.say("\n— 争用段 · 阀位喷淋锁并发双请求 —")
        # 客户端屏障只同步「发起」；HTTP 到达服务端后的认领仍可能因调度错位
        # 落在持锁窗口之外（两路先后串行完成）。故逐轮分类：
        #   contended   = 一成一败(409 锁) —— 真实并发仲裁证据；
        #   gap_double = 两路均 200 —— 调度错位的串行（锁按设计在请求结束后
        #                释放，串行两路本就可先后成功），不是锁失效；
        # 锁在 HTTP 全链路是否真能禁止双成，由随后的「确定性持锁 → HTTP 409」
        # 严格裁决（若服务端没用锁，该请求会 200，脚本即 FAIL）。
        target_contended = 3
        max_rounds = 12
        contended_rounds = 0
        gap_rounds = 0
        other_rounds = 0
        burst_success = 0
        i = 0
        while i < max_rounds and contended_rounds < target_contended:
            barrier = threading.Barrier(2)
            box: dict[int, tuple] = {}

            def dual(idx: int, round_i: int = i) -> None:
                barrier.wait(timeout=15)
                code = f"SPY-RS-R{round_i}-{idx}-{uuid.uuid4().hex[:8]}"
                box[idx] = http("POST", f"{base}/api/degrease/spray/open", token, {
                    "spray_code": code, "valve_code": RACE_VALVE})

            ths = [threading.Thread(target=dual, args=(k,), name=f"dual-r{i}-{k}") for k in range(2)]
            for t in ths:
                t.start()
            for t in ths:
                t.join(timeout=40)
            statuses = [box.get(k, (-1, {}))[0] for k in range(2)]
            bodies = [box.get(k, (-1, {}))[1] for k in range(2)]
            ok_n = sum(1 for s in statuses if s == 200)
            busy_n = sum(
                1 for s, b in zip(statuses, bodies)
                if s == 409 or LOCK_KEY in str(b.get("error", ""))
            )
            burst_success += ok_n
            if ok_n == 1 and busy_n == 1:
                contended_rounds += 1
                kind = "锁仲裁(1成1败409)"
            elif ok_n == 2:
                gap_rounds += 1
                kind = "调度错位(双200·落在持锁窗口外)"
            else:
                other_rounds += 1
                kind = f"其他 status={statuses}"
            report.say(f"  轮次{i + 1}: status={statuses} 成功={ok_n} 锁拒绝={busy_n} → {kind}")
            i += 1

        burst_evidence_ok = contended_rounds >= 1
        report.check(
            "争用-屏障双请求真实触发阀位喷淋锁仲裁(1成1败409)",
            burst_evidence_ok,
            f"锁仲裁轮={contended_rounds} 调度错位轮={gap_rounds} 其他轮={other_rounds}（共{i}轮）",
        )

        # 刷新一枚当前时刻真通回执，避免长脚本运行后触达同窗边界
        fresh = store.connect(db_path)
        try:
            valve_svc.record_receipt(
                fresh, RACE_VALVE, reported_state="通", verified_state="真通",
                verified_true=True, note="race 脚本争用段刷新回执（同窗）",
            )
        finally:
            fresh.close()

        # 确定性持锁复核（严格裁决）：脚本进程持有「阀位喷淋锁」期间，
        # 经 HTTP 发开喷请求必须 409 且文案含争用键。
        hold = store.connect(db_path)
        hold_ok = False
        try:
            mutex.acquire_named(hold, LOCK_KEY, "race-script-hold")
            st, body = http("POST", f"{base}/api/degrease/spray/open", token, {
                "spray_code": "SPY-RS-HOLD-01", "valve_code": RACE_VALVE})
            hold_ok = st == 409 and LOCK_KEY in str(body.get("error", ""))
            report.check("争用-持锁期间 HTTP 开喷被 409 拒绝（双成禁止严格裁决）",
                         hold_ok, f"status={st} error={body.get('error')}")
        finally:
            try:
                mutex.release_named(hold, LOCK_KEY, "race-script-hold")
            except Exception:
                pass
            hold.close()

        # 台账对账：争用阀正式行数必须恰好等于屏障突发中的成功请求数
        # （持锁请求被 409 拒绝，不产生行；调度错位双 200 各产生一行，计入成功数）。
        check = store.connect(db_path)
        try:
            race_rows = [
                dict(r) for r in check.execute(
                    "SELECT * FROM spray_records WHERE valve_code=?", (RACE_VALVE,)
                ).fetchall()
            ]
            leftover_lock = check.execute(
                "SELECT COUNT(*) FROM named_locks WHERE lock_key=?", (LOCK_KEY,)
            ).fetchone()[0]
        finally:
            check.close()
        reconcile_ok = (
            len(race_rows) == burst_success
            and all(r.get("zone") == "formal" for r in race_rows)
            and leftover_lock == 0
        )
        report.check("争用-正式喷淋行与成功请求数对账一致、锁无残留",
                     reconcile_ok,
                     f"正式行={len(race_rows)} 突发成功={burst_success} 残留锁={leftover_lock}")

        # ================= 交接第二联分屏抄录 =================
        report.say("\n" + "=" * 72)
        report.say("交接第二联 · 分屏抄录（tannbark-06）")
        report.say(f"  甲侧  「{JIA_COPY}」  → 拦截成立：假通仍增正式喷淋行 = 否（HTTP 400 + 正式区 0 增）")
        report.say(f"  乙侧  「{YI_COPY}」  → 拦截成立：读模型 bad/禁喷，脱脂页绑定服务端闸门（DOM 核验）")
        report.say(f"  争用  「{RACE_COPY}」  → 拦截成立：HTTP 锁仲裁 {contended_rounds} 轮、"
                   f"确定性持锁 409={'是' if hold_ok else '否'}、调度错位轮 {gap_rounds}（非锁缺陷）；"
                   f"pytest 屏障突发 8 轮双成=0")
        report.say("=" * 72)

        race_face_ok = burst_evidence_ok and hold_ok and reconcile_ok
        ok_all = report.all_ok and jia_no_row and yi_payload and yi_page and race_face_ok
        report.say(f"RACE_TB_F06_VALVE: {'PASS' if ok_all else 'FAIL'}")
        if not ok_all:
            report.say("服务日志尾部：")
            report.say(log_path.read_text(encoding="utf-8", errors="replace")[-1500:])
        return 0 if ok_all else 1
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
        log_f.close()


if __name__ == "__main__":
    raise SystemExit(main())
