"""本地可视化页的只读汇总与日表组装（渠道强制隔离）。

@author jiaolin
"""

from __future__ import annotations

from typing import Any, Optional

import pandas as pd

from qdii_limit.constants import SOURCE_CHANNEL_AXL, SOURCE_CHANNEL_EM
from qdii_limit.store import LimitArchive
from qdii_limit.timeutil import today_shanghai
from qdii_limit.watchlist import resolve_watchlist_path, watchlist_codes, watchlist_source

VALID_CHANNELS = {SOURCE_CHANNEL_EM, SOURCE_CHANNEL_AXL}
MODE_THRESHOLD = "threshold"
MODE_ALL = "all"


def require_channel(source_channel: str) -> str:
    """校验渠道，禁止缺省混用。

    @param source_channel: 获取渠道
    @return: 合法渠道名
    """
    channel = str(source_channel or "").strip()
    if channel not in VALID_CHANNELS:
        raise ValueError(f"source_channel must be one of {sorted(VALID_CHANNELS)}")
    return channel


def filter_day_channel(
    archive: LimitArchive,
    *,
    as_of_date: str,
    source_channel: str,
) -> pd.DataFrame:
    """返回指定日 + 单一渠道的全部归档行。

    @param archive: 归档
    @param as_of_date: 业务日
    @param source_channel: 渠道
    @return: DataFrame
    """
    channel = require_channel(source_channel)
    day = str(as_of_date).strip()
    if not day:
        raise ValueError("as_of_date is required")
    df = archive.read_all()
    if df.empty:
        return df
    out = df[(df["as_of_date"] == day) & (df["source_channel"] == channel)].copy()
    return out.reset_index(drop=True)


def summarize_day(
    rows: pd.DataFrame,
    *,
    watchlist_size: int,
) -> dict[str, Any]:
    """按单日单渠道行计算摘要卡片。

    @param rows: 已按日+渠道过滤的行
    @param watchlist_size: 监视清单规模
    @return: 摘要字典
    """
    if rows.empty:
        return {
            "open_meets_threshold": 0,
            "open_below_threshold": 0,
            "paused_or_closed": 0,
            "archived_rows": 0,
            "watchlist_size": int(watchlist_size),
            "last_fetched_at": None,
        }

    open_mask = rows["is_open"].astype(bool)
    meet_mask = rows["meets_threshold_50"].astype(bool)
    open_meets = int((open_mask & meet_mask).sum())
    open_below = int((open_mask & ~meet_mask).sum())
    paused = int((~open_mask).sum())
    fetched = rows["fetched_at"].astype(str).replace("", pd.NA).dropna()
    last_fetched = None if fetched.empty else str(fetched.max())
    return {
        "open_meets_threshold": open_meets,
        "open_below_threshold": open_below,
        "paused_or_closed": paused,
        "archived_rows": int(len(rows)),
        "watchlist_size": int(watchlist_size),
        "last_fetched_at": last_fetched,
    }


def _format_limit_display(row: pd.Series) -> str:
    if bool(row.get("limit_unlimited")):
        return "不限"
    raw = str(row.get("limit_raw") or "").strip()
    if raw:
        return raw
    amount = row.get("limit_amount")
    if amount is None or (isinstance(amount, float) and pd.isna(amount)):
        return "—"
    return str(amount)


def rows_to_table_items(
    rows: pd.DataFrame,
    *,
    mode: str = MODE_THRESHOLD,
    query: str = "",
) -> list[dict[str, Any]]:
    """组装主表行；默认仅达标。

    @param rows: 日+渠道行
    @param mode: threshold|all
    @param query: 代码/名称搜索
    @return: 行字典列表
    """
    if mode not in {MODE_THRESHOLD, MODE_ALL}:
        raise ValueError("mode must be threshold or all")
    if rows.empty:
        return []

    frame = rows.copy()
    if mode == MODE_THRESHOLD:
        frame = frame[frame["is_open"].astype(bool) & frame["meets_threshold_50"].astype(bool)]

    q = str(query or "").strip().lower()
    if q:
        code_match = frame["fund_code"].astype(str).str.lower().str.contains(q, regex=False)
        name_match = frame["fund_name"].astype(str).str.lower().str.contains(q, regex=False)
        frame = frame[code_match | name_match]

    frame = frame.sort_values(by=["fund_code"], kind="mergesort").reset_index(drop=True)
    items: list[dict[str, Any]] = []
    for _, row in frame.iterrows():
        items.append(
            {
                "fund_code": str(row.get("fund_code") or ""),
                "fund_name": str(row.get("fund_name") or ""),
                "index_type": str(row.get("index_type") or ""),
                "status_raw": str(row.get("status_raw") or ""),
                "limit_display": _format_limit_display(row),
                "limit_raw": str(row.get("limit_raw") or ""),
                "limit_amount": (
                    None
                    if row.get("limit_amount") is None or pd.isna(row.get("limit_amount"))
                    else float(row.get("limit_amount"))
                ),
                "limit_unlimited": bool(row.get("limit_unlimited")),
                "is_open": bool(row.get("is_open")),
                "meets_threshold_50": bool(row.get("meets_threshold_50")),
                "source_channel": str(row.get("source_channel") or ""),
                "fetched_at": str(row.get("fetched_at") or ""),
            }
        )
    return items


def build_day_payload(
    archive: LimitArchive,
    *,
    as_of_date: Optional[str] = None,
    source_channel: str = SOURCE_CHANNEL_EM,
    mode: str = MODE_THRESHOLD,
    query: str = "",
) -> dict[str, Any]:
    """组装单日视图（摘要 + 表格），渠道强制单一。

    @param archive: 归档
    @param as_of_date: 业务日，默认上海今日
    @param source_channel: 渠道
    @param mode: 表格模式
    @param query: 搜索
    @return: API 载荷
    """
    channel = require_channel(source_channel)
    day = (as_of_date or today_shanghai()).strip()
    rows = filter_day_channel(archive, as_of_date=day, source_channel=channel)
    codes = watchlist_codes(data_dir=archive.data_dir)
    summary = summarize_day(rows, watchlist_size=len(codes))
    items = rows_to_table_items(rows, mode=mode, query=query)
    return {
        "as_of_date": day,
        "source_channel": channel,
        "mode": mode,
        "query": query,
        "today": today_shanghai(),
        "watchlist_path": str(resolve_watchlist_path(archive.data_dir)),
        "watchlist_source": watchlist_source(archive.data_dir),
        "summary": summary,
        "items": items,
        "item_count": len(items),
    }


def build_history_payload(
    archive: LimitArchive,
    *,
    date_from: str,
    date_to: str,
    source_channel: str,
) -> dict[str, Any]:
    """按日期范围汇总每日达标数（必须指定渠道）。

    @param archive: 归档
    @param date_from: 起始日
    @param date_to: 结束日
    @param source_channel: 渠道
    @return: API 载荷
    """
    channel = require_channel(source_channel)
    start = str(date_from or "").strip()
    end = str(date_to or "").strip()
    if not start or not end:
        raise ValueError("date_from and date_to are required")
    if start > end:
        raise ValueError("date_from must be <= date_to")

    df = archive.read_all()
    days: list[dict[str, Any]] = []
    if not df.empty:
        scoped = df[
            (df["source_channel"] == channel)
            & (df["as_of_date"] >= start)
            & (df["as_of_date"] <= end)
        ]
        if not scoped.empty:
            for day, group in scoped.groupby("as_of_date", sort=True):
                meets = int(
                    (
                        group["is_open"].astype(bool)
                        & group["meets_threshold_50"].astype(bool)
                    ).sum()
                )
                days.append(
                    {
                        "as_of_date": str(day),
                        "source_channel": channel,
                        "archived_rows": int(len(group)),
                        "open_meets_threshold": meets,
                    }
                )
    return {
        "date_from": start,
        "date_to": end,
        "source_channel": channel,
        "days": days,
    }
