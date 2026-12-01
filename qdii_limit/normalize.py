"""申购状态与日累计限额口径归一化。"""

from __future__ import annotations

import math
import re
from typing import Any, Optional, Tuple

from qdii_limit.constants import DEFAULT_THRESHOLD_YUAN, EM_UNLIMITED_AMOUNT_THRESHOLD

_UNLIMITED_TOKENS = {
    "不限",
    "无限",
    "无限额",
    "无限制",
    "不限额",
    "unlimited",
    "UNLIMITED",
}

_CLOSED_TOKENS = (
    "暂停",
    "停止申购",
    "暂停申购",
    "代销暂停",
    "封闭",
    "认购",
    "不可申购",
    "停止",
)

_OPEN_TOKENS = (
    "开放申购",
    "开放",
    "限大额",
    "限制大额",
    "可申购",
)


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    text = str(value).strip()
    if text.lower() in {"nan", "none", "null", "<na>"}:
        return ""
    return text


def parse_limit_raw(limit_raw: Any) -> Tuple[Optional[float], bool, str]:
    """解析日累计限定金额。

    @param limit_raw: 原始限额（数字、字符串「不限」/「无限额」、带「万」单位等）
    @return: (limit_amount, limit_unlimited, limit_raw_text)
    """
    text = _as_text(limit_raw)
    if text == "":
        return None, False, ""

    compact = text.replace(",", "").replace("，", "").replace(" ", "")
    if compact in _UNLIMITED_TOKENS:
        return None, True, text

    # 东财数值型「无限额」哨兵
    try:
        numeric = float(compact)
        if numeric >= EM_UNLIMITED_AMOUNT_THRESHOLD:
            return None, True, text
        if numeric < 0:
            return None, False, text
        return numeric, False, text
    except ValueError:
        pass

    wan_match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)万", compact)
    if wan_match:
        return float(wan_match.group(1)) * 10000.0, False, text

    yi_match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)亿", compact)
    if yi_match:
        return float(yi_match.group(1)) * 100000000.0, False, text

    yuan_match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)元?", compact)
    if yuan_match:
        amount = float(yuan_match.group(1))
        if amount >= EM_UNLIMITED_AMOUNT_THRESHOLD:
            return None, True, text
        return amount, False, text

    return None, False, text


def infer_is_open(status_raw: Any, *, prefer_agency: bool = False) -> bool:
    """判断主口径是否可申购。

    安鑫乐公告口径：出现「代销暂停」视为不可申购（场外代销主口径）。
    东财行口径：申购状态含开放/限大额视为开放；暂停申购视为关闭。

    @param status_raw: 原始状态文本
    @param prefer_agency: 是否按代销公告口径解析
    @return: 是否开放申购
    """
    text = _as_text(status_raw)
    if text == "":
        return False

    if prefer_agency and "代销暂停" in text:
        return False

    for token in _CLOSED_TOKENS:
        if token in text:
            # 「限大额」含「限」但不含暂停语义；上面 closed 不含「限」
            return False

    for token in _OPEN_TOKENS:
        if token in text:
            return True

    return False


def meets_threshold(
    *,
    is_open: bool,
    limit_amount: Optional[float],
    limit_unlimited: bool,
    threshold: float = DEFAULT_THRESHOLD_YUAN,
) -> bool:
    """开放且（不限 或 限额 >= threshold）时为 True；阈值含等号。

    @param is_open: 是否开放
    @param limit_amount: 日累计限额（元）
    @param limit_unlimited: 是否不限
    @param threshold: 金额阈值，默认 50
    @return: 是否满足阈值
    """
    if not is_open:
        return False
    if limit_unlimited:
        return True
    if limit_amount is None:
        return False
    return float(limit_amount) >= float(threshold)


def normalize_row(
    *,
    as_of_date: str,
    fund_code: str,
    fund_name: str,
    status_raw: Any,
    limit_raw: Any,
    source_channel: str,
    fetched_at: str,
    source_api: str = "",
    source_url: str = "",
    agency_status: Any = "",
    agency_limit: Any = "",
    direct_status: Any = "",
    direct_limit: Any = "",
    index_type: str = "",
    prefer_agency: Optional[bool] = None,
    threshold: float = DEFAULT_THRESHOLD_YUAN,
) -> dict:
    """将一行原始数据归一化为归档字段。

    @return: 归档字典
    """
    code = _as_text(fund_code).zfill(6) if _as_text(fund_code).isdigit() else _as_text(fund_code)
    if prefer_agency is None:
        prefer_agency = source_channel == "安鑫乐"

    status_text = _as_text(status_raw)
    if prefer_agency and not status_text and _as_text(agency_status):
        status_text = _as_text(agency_status)

    limit_value = limit_raw
    if prefer_agency and (_as_text(limit_raw) == "") and (_as_text(agency_limit) != ""):
        limit_value = agency_limit

    amount, unlimited, limit_text = parse_limit_raw(limit_value)
    open_flag = infer_is_open(status_text, prefer_agency=prefer_agency)
    meet = meets_threshold(
        is_open=open_flag,
        limit_amount=amount,
        limit_unlimited=unlimited,
        threshold=threshold,
    )

    return {
        "as_of_date": _as_text(as_of_date),
        "fund_code": code,
        "fund_name": _as_text(fund_name),
        "status_raw": status_text,
        "limit_raw": limit_text if limit_text else _as_text(limit_value),
        "limit_amount": amount,
        "limit_unlimited": bool(unlimited),
        "is_open": bool(open_flag),
        "meets_threshold_50": bool(meet),
        "source_channel": _as_text(source_channel),
        "source_api": _as_text(source_api),
        "source_url": _as_text(source_url),
        "fetched_at": _as_text(fetched_at),
        "agency_status": _as_text(agency_status),
        "agency_limit": _as_text(agency_limit),
        "direct_status": _as_text(direct_status),
        "direct_limit": _as_text(direct_limit),
        "index_type": _as_text(index_type),
    }
