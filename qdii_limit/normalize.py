"""申购状态与日累计限额口径归一化。

@author jiaolin
"""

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
    "代销暂停",
    "暂停申购",
    "停止申购",
    "不可申购",
    "封闭",
    "认购",
    "停止",
)

_OPEN_TOKENS = (
    "开放申购",
    "限额申购",
    "限大额",
    "限制大额",
    "可申购",
    "代销开放",
    "开放",
)

_AMOUNT_TOKEN_RE = re.compile(
    r"(?P<num>[0-9]+(?:\.[0-9]+)?)\s*(?P<unit>万元|万|亿元|亿|元)?"
)
_AGENCY_SEGMENT_RE = re.compile(r"代销\s*(?P<body>.*?)(?=直销|$)")
_DIRECT_SEGMENT_RE = re.compile(r"直销\s*(?P<body>.*?)(?=代销|$)")


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    text = str(value).strip()
    if text.lower() in {"nan", "none", "null", "<na>"}:
        return ""
    if text in {"—", "–", "-", "－"}:
        return ""
    return text


def _parse_bool(value: Any) -> Optional[bool]:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(value, float) and math.isnan(value):
            return None
        return bool(value)
    text = _as_text(value).lower()
    if text == "":
        return None
    if text in {"1", "true", "t", "yes", "y", "是"}:
        return True
    if text in {"0", "false", "f", "no", "n", "否"}:
        return False
    return None


def _parse_optional_float(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if isinstance(value, float) and math.isnan(value):
            return None
        return float(value)
    text = _as_text(value)
    if text == "":
        return None
    amount, unlimited, _ = parse_limit_raw(text)
    if unlimited:
        return None
    return amount


def _parse_amount_token(text: str) -> Tuple[Optional[float], bool]:
    """解析单个金额片段，支持「50」「50元」「1万」「1万元」「不限」。"""
    raw = _as_text(text)
    if raw == "":
        return None, False
    compact = raw.replace(",", "").replace("，", "").replace(" ", "")
    if compact in _UNLIMITED_TOKENS:
        return None, True
    if "暂停" in compact:
        return None, False

    match = _AMOUNT_TOKEN_RE.fullmatch(compact)
    if not match:
        # 「50元10×」等：取首个金额
        search = _AMOUNT_TOKEN_RE.search(compact)
        if not search:
            return None, False
        match = search

    number = float(match.group("num"))
    unit = match.group("unit") or ""
    if unit in {"万", "万元"}:
        amount = number * 10000.0
    elif unit in {"亿", "亿元"}:
        amount = number * 100000000.0
    else:
        amount = number
    if amount >= EM_UNLIMITED_AMOUNT_THRESHOLD:
        return None, True
    if amount < 0:
        return None, False
    return amount, False


def parse_limit_raw(limit_raw: Any) -> Tuple[Optional[float], bool, str]:
    """解析日累计限定金额。

    @param limit_raw: 原始限额（数字、字符串「不限」/「无限额」、带「万」单位等）
    @return: (limit_amount, limit_unlimited, limit_raw_text)
    """
    text = _as_text(limit_raw)
    if text == "":
        return None, False, ""

    # 东财数值型「无限额」哨兵 / 纯数字
    if isinstance(limit_raw, (int, float)) and not isinstance(limit_raw, bool):
        numeric = float(limit_raw)
        if math.isnan(numeric):
            return None, False, ""
        if numeric >= EM_UNLIMITED_AMOUNT_THRESHOLD:
            return None, True, text
        if numeric < 0:
            return None, False, text
        return numeric, False, text

    compact = text.replace(",", "").replace("，", "").replace(" ", "")
    if compact in _UNLIMITED_TOKENS:
        return None, True, text

    try:
        numeric = float(compact)
        if numeric >= EM_UNLIMITED_AMOUNT_THRESHOLD:
            return None, True, text
        if numeric < 0:
            return None, False, text
        return numeric, False, text
    except ValueError:
        pass

    # 安鑫乐复合文案：主口径取代销
    if "代销" in text or "直销" in text:
        parsed = parse_anxinle_limit_text(text)
        if parsed["agency_paused"]:
            return None, False, text
        if parsed["agency_unlimited"]:
            return None, True, text
        if parsed["agency_amount"] is not None:
            return parsed["agency_amount"], False, text
        return None, False, text

    amount, unlimited = _parse_amount_token(text)
    return amount, unlimited, text


def parse_anxinle_limit_text(limit_raw: Any) -> dict[str, Any]:
    """解析安鑫乐代销/直销复合限额文案。

    @param limit_raw: 如「代销 50元 直销 500元 10×」「代销暂停 直销 200元」「1万元」
    @return: agency/direct 金额与暂停标记
    """
    text = _as_text(limit_raw)
    result = {
        "agency_amount": None,
        "agency_unlimited": False,
        "agency_paused": False,
        "agency_limit_text": "",
        "direct_amount": None,
        "direct_unlimited": False,
        "direct_paused": False,
        "direct_limit_text": "",
        "raw": text,
    }
    if text == "":
        return result

    if "代销" not in text and "直销" not in text:
        amount, unlimited = _parse_amount_token(text)
        result["agency_amount"] = amount
        result["agency_unlimited"] = unlimited
        result["agency_limit_text"] = text
        return result

    agency_match = _AGENCY_SEGMENT_RE.search(text)
    direct_match = _DIRECT_SEGMENT_RE.search(text)
    if agency_match:
        body = agency_match.group("body").strip()
        result["agency_limit_text"] = body or "代销"
        if body == "" or "暂停" in body:
            result["agency_paused"] = True
        else:
            amount, unlimited = _parse_amount_token(body)
            result["agency_amount"] = amount
            result["agency_unlimited"] = unlimited
    if direct_match:
        body = direct_match.group("body").strip()
        # 去掉尾部倍率等噪声，如「500元 10×」
        body = re.split(r"\d+×", body, maxsplit=1)[0].strip()
        result["direct_limit_text"] = body or "直销"
        if body == "" or "暂停" in body:
            result["direct_paused"] = True
        else:
            amount, unlimited = _parse_amount_token(body)
            result["direct_amount"] = amount
            result["direct_unlimited"] = unlimited
    return result


def infer_is_open(
    status_raw: Any,
    *,
    prefer_agency: bool = False,
    limit_raw: Any = "",
    agency_paused: Optional[bool] = None,
) -> bool:
    """判断主口径是否可申购。

    安鑫乐公告口径：出现「代销暂停」视为不可申购（场外代销主口径）。
    「限额申购」视为可申购（除非代销暂停）。
    东财行口径：申购状态含开放/限大额视为开放；暂停申购视为关闭。

    @param status_raw: 原始状态文本
    @param prefer_agency: 是否按代销公告口径解析
    @param limit_raw: 限额原文（用于检测代销暂停）
    @param agency_paused: 官方/显式代销暂停标记
    @return: 是否开放申购
    """
    if agency_paused is True:
        return False

    text = _as_text(status_raw)
    limit_text = _as_text(limit_raw)

    if prefer_agency:
        if "代销暂停" in text or "代销暂停" in limit_text:
            return False
        if agency_paused is None and limit_text:
            parsed = parse_anxinle_limit_text(limit_text)
            if parsed["agency_paused"]:
                return False

    if text == "":
        return False

    for token in _CLOSED_TOKENS:
        if token in text:
            return False

    # 裸「暂停」仍视为关闭（兼容旧样例「代销暂停」已被上面覆盖）
    if "暂停" in text and "限额申购" not in text:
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
    official_limit_amount: Any = None,
    official_is_open: Any = None,
    official_meets_threshold_50: Any = None,
    official_agency_limit_amount: Any = None,
    official_agency_paused: Any = None,
) -> dict:
    """将一行原始数据归一化为归档字段。

    若官方归档已带计算列（limit_amount / is_open / meets_threshold_50 等），优先采用。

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

    agency_status_text = _as_text(agency_status)
    agency_limit_text = _as_text(agency_limit)
    direct_status_text = _as_text(direct_status)
    direct_limit_text = _as_text(direct_limit)

    official_paused = _parse_bool(official_agency_paused)
    official_open = _parse_bool(official_is_open)
    official_meet = _parse_bool(official_meets_threshold_50)
    official_amount = _parse_optional_float(official_limit_amount)
    official_agency_amount = _parse_optional_float(official_agency_limit_amount)

    parsed_axl = None
    if prefer_agency and _as_text(limit_value):
        parsed_axl = parse_anxinle_limit_text(limit_value)
        if not agency_limit_text and parsed_axl["agency_limit_text"]:
            agency_limit_text = parsed_axl["agency_limit_text"]
        if not direct_limit_text and parsed_axl["direct_limit_text"]:
            direct_limit_text = parsed_axl["direct_limit_text"]
        if official_paused is None and parsed_axl["agency_paused"]:
            official_paused = True

    amount, unlimited, limit_text = parse_limit_raw(limit_value)
    if official_agency_amount is not None:
        amount = official_agency_amount
        unlimited = False
    elif official_amount is not None:
        amount = official_amount
        unlimited = False

    if official_open is not None:
        open_flag = bool(official_open) and official_paused is not True
    else:
        open_flag = infer_is_open(
            status_text,
            prefer_agency=prefer_agency,
            limit_raw=limit_value,
            agency_paused=official_paused,
        )

    if official_meet is not None and official_open is not None:
        meet = bool(official_meet) and open_flag
    else:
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
        "agency_status": agency_status_text,
        "agency_limit": agency_limit_text,
        "direct_status": direct_status_text,
        "direct_limit": direct_limit_text,
        "index_type": _as_text(index_type),
    }
