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
EMPTY_NO_ARCHIVE = "no_archive"
EMPTY_NO_QUALIFYING = "no_qualifying"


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


def archive_date_range(
    archive: LimitArchive,
    *,
    source_channel: str,
) -> dict[str, Optional[str]]:
    """返回单一渠道已归档的最早/最晚业务日。

    @param archive: 归档
    @param source_channel: 渠道
    @return: date_min / date_max
    """
    channel = require_channel(source_channel)
    df = archive.read_all()
    if df.empty:
        return {"date_min": None, "date_max": None, "source_channel": channel}
    scoped = df[df["source_channel"] == channel]
    if scoped.empty:
        return {"date_min": None, "date_max": None, "source_channel": channel}
    dates = sorted(scoped["as_of_date"].astype(str).unique().tolist())
    return {
        "date_min": dates[0],
        "date_max": dates[-1],
        "source_channel": channel,
    }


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
            "coverage_hint": None,
        }

    open_mask = rows["is_open"].astype(bool)
    meet_mask = rows["meets_threshold_50"].astype(bool)
    open_meets = int((open_mask & meet_mask).sum())
    open_below = int((open_mask & ~meet_mask).sum())
    paused = int((~open_mask).sum())
    fetched = rows["fetched_at"].astype(str).replace("", pd.NA).dropna()
    last_fetched = None if fetched.empty else str(fetched.max())
    archived_rows = int(len(rows))
    coverage_hint = None
    if watchlist_size > 0 and archived_rows < watchlist_size:
        coverage_hint = (
            f"当日该渠道归档 {archived_rows} 行，少于监视清单 {watchlist_size} 只"
            "（可能源站缺行，不一定是导入丢失）。"
        )
    return {
        "open_meets_threshold": open_meets,
        "open_below_threshold": open_below,
        "paused_or_closed": paused,
        "archived_rows": archived_rows,
        "watchlist_size": int(watchlist_size),
        "last_fetched_at": last_fetched,
        "coverage_hint": coverage_hint,
    }


def _format_limit_display(row: pd.Series) -> str:
    if bool(row.get("limit_unlimited")):
        return "不限"
    amount = row.get("limit_amount")
    if amount is not None and not (isinstance(amount, float) and pd.isna(amount)):
        value = float(amount)
        if value >= 10000 and value % 10000 == 0:
            return f"{int(value // 10000)}万元"
        if value == int(value):
            return f"{int(value)}元"
        return f"{value}元"
    raw = str(row.get("limit_raw") or "").strip()
    if raw:
        return raw
    return "—"


def _agency_paused_flag(row: pd.Series) -> bool:
    agency_limit = str(row.get("agency_limit") or "")
    limit_raw = str(row.get("limit_raw") or "")
    status = str(row.get("status_raw") or "")
    if "代销暂停" in agency_limit or "代销暂停" in limit_raw or "代销暂停" in status:
        return True
    if agency_limit.strip() == "暂停":
        return True
    return False


def _row_to_item(row: pd.Series) -> dict[str, Any]:
    agency_paused = _agency_paused_flag(row)
    return {
        "as_of_date": str(row.get("as_of_date") or ""),
        "fund_code": str(row.get("fund_code") or ""),
        "fund_name": str(row.get("fund_name") or ""),
        "index_type": str(row.get("index_type") or ""),
        "status_raw": str(row.get("status_raw") or ""),
        "status_display": _status_display(row, agency_paused=agency_paused),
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
        "agency_paused": agency_paused,
        "agency_limit": str(row.get("agency_limit") or ""),
        "direct_limit": str(row.get("direct_limit") or ""),
        "agency_limit_display": str(row.get("agency_limit") or "") or "—",
        "direct_limit_display": str(row.get("direct_limit") or "") or "—",
        "source_channel": str(row.get("source_channel") or ""),
        "fetched_at": str(row.get("fetched_at") or ""),
        "row_kind": _row_kind(row, agency_paused=agency_paused),
    }


def _status_display(row: pd.Series, *, agency_paused: bool) -> str:
    status = str(row.get("status_raw") or "").strip() or "—"
    if agency_paused and "代销暂停" not in status:
        return f"{status}（代销暂停）"
    return status


def _row_kind(row: pd.Series, *, agency_paused: bool) -> str:
    if agency_paused or not bool(row.get("is_open")):
        return "paused"
    if bool(row.get("meets_threshold_50")):
        return "qualifying"
    return "insufficient"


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
    return [_row_to_item(row) for _, row in frame.iterrows()]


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
    date_range = archive_date_range(archive, source_channel=channel)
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
        "archive_range": date_range,
    }


def build_history_payload(
    archive: LimitArchive,
    *,
    date_from: str,
    date_to: str,
    source_channel: str,
    mode: str = MODE_THRESHOLD,
    query: str = "",
) -> dict[str, Any]:
    """按日期范围汇总每日达标数，并返回基金×日期明细（必须指定渠道）。

    @param archive: 归档
    @param date_from: 起始日
    @param date_to: 结束日
    @param source_channel: 渠道
    @param mode: threshold|all
    @param query: 代码/名称搜索
    @return: API 载荷
    """
    channel = require_channel(source_channel)
    if mode not in {MODE_THRESHOLD, MODE_ALL}:
        raise ValueError("mode must be threshold or all")
    start = str(date_from or "").strip()
    end = str(date_to or "").strip()
    if not start or not end:
        raise ValueError("date_from and date_to are required")
    if start > end:
        raise ValueError("date_from must be <= date_to")

    df = archive.read_all()
    days: list[dict[str, Any]] = []
    items: list[dict[str, Any]] = []
    empty_kind: Optional[str] = EMPTY_NO_ARCHIVE
    watchlist_size = len(watchlist_codes(data_dir=archive.data_dir))

    if not df.empty:
        scoped = df[
            (df["source_channel"] == channel)
            & (df["as_of_date"] >= start)
            & (df["as_of_date"] <= end)
        ].copy()
        if not scoped.empty:
            empty_kind = None
            for day, group in scoped.groupby("as_of_date", sort=True):
                meets = int(
                    (
                        group["is_open"].astype(bool)
                        & group["meets_threshold_50"].astype(bool)
                    ).sum()
                )
                archived_rows = int(len(group))
                coverage_hint = None
                if watchlist_size > 0 and archived_rows < watchlist_size:
                    coverage_hint = (
                        f"归档 {archived_rows}/{watchlist_size}（少于监视清单）"
                    )
                days.append(
                    {
                        "as_of_date": str(day),
                        "source_channel": channel,
                        "archived_rows": archived_rows,
                        "open_meets_threshold": meets,
                        "coverage_hint": coverage_hint,
                    }
                )

            detail = scoped
            if mode == MODE_THRESHOLD:
                detail = detail[
                    detail["is_open"].astype(bool) & detail["meets_threshold_50"].astype(bool)
                ]
            q = str(query or "").strip().lower()
            if q and not detail.empty:
                code_match = (
                    detail["fund_code"].astype(str).str.lower().str.contains(q, regex=False)
                )
                name_match = (
                    detail["fund_name"].astype(str).str.lower().str.contains(q, regex=False)
                )
                detail = detail[code_match | name_match]
            if not detail.empty:
                detail = detail.sort_values(
                    by=["as_of_date", "fund_code"],
                    ascending=[False, True],
                    kind="mergesort",
                ).reset_index(drop=True)
                items = [_row_to_item(row) for _, row in detail.iterrows()]
            elif mode == MODE_THRESHOLD:
                empty_kind = EMPTY_NO_QUALIFYING

    return {
        "date_from": start,
        "date_to": end,
        "source_channel": channel,
        "mode": mode,
        "query": query,
        "days": days,
        "items": items,
        "item_count": len(items),
        "empty_kind": empty_kind,
        "archive_range": archive_date_range(archive, source_channel=channel),
    }
