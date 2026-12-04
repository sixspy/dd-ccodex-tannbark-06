"""业务不变量与校验。"""
from __future__ import annotations


class RuleError(Exception):
    """可预期业务拒绝。"""


class PermError(PermissionError):
  pass


def require_text(value: str, label: str, min_len: int = 1, max_len: int = 120) -> str:
    v = (value or "").strip()
    if len(v) < min_len:
        raise RuleError(f"{label}不能为空")
    if len(v) > max_len:
        raise RuleError(f"{label}过长")
    return v


def require_positive(n: float, label: str) -> float:
    try:
        x = float(n)
    except (TypeError, ValueError) as exc:
        raise RuleError(f"{label}须为数字") from exc
    if x <= 0:
        raise RuleError(f"{label}须大于零")
    return x


def require_non_negative(n: float, label: str) -> float:
    try:
        x = float(n)
    except (TypeError, ValueError) as exc:
        raise RuleError(f"{label}须为数字") from exc
    if x < 0:
        raise RuleError(f"{label}不能为负")
    return x


# 浸酸 pH 合理区间（演示口径）
PICKLE_PH_MIN = 1.8
PICKLE_PH_MAX = 3.2

# 厚度检选合格带（毫米）
GAUGE_THICK_MIN = 0.9
GAUGE_THICK_MAX = 1.6

# 未封存鞣液禁止正式结批
LIQUOR_MUST_SEAL_FOR_FORMAL = True

# 厚度不合格禁止裁样发运扣面积
GAUGE_MUST_PASS_FOR_CUT = True

# ---------------------------------------------------------------------------
# tannbark-06 · 脱脂溶剂蒸汽阀位假通禁开喷淋
# 落库正确性口径择一写死：甲（阀位真通核验 + 正式喷淋写入同一数据库事务，
# 失败则正式区不增行）。禁止两路并用（不启用乙路径影子喷淋匣）。
# ---------------------------------------------------------------------------
F06_TASK_ID = "tannbark-06"
F06_FIXTURE_NAME = "阀位假通却开喷淋"
F06_INCIDENT_FINGERPRINT = "己班蒸汽阀位假通却开脱脂喷淋"
F06_MAIN_LINK = "脱脂溶剂蒸汽阀位假通禁开喷淋"
F06_PATH_CHOICE = "甲"

# 争用键（锁争用服务与并发脚本共用的业务键）
VALVE_SPRAY_LOCK_KEY = "阀位喷淋锁"

# 阀位真通回执与喷淋戳的同窗容差（秒）
VALVE_SPRAY_WINDOW_SEC = 120

# 假通拒绝口径
VALVE_FALSE_CONNECT_FORBID_SPRAY = True