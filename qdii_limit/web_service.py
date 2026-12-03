"""本地可视化页的只读汇总与日表组装（渠道强制隔离）。

@author jiaolin
"""

from __future__ import annotations

from typing import Any, Optional

import pandas as pd

from qdii_limit.constants import (
    EM_UNLIMITED_AMOUNT_THRESHOLD,
    SOURCE_CHANNEL_AXL,
    SOURCE_CHANNEL_EM,
    resolve_quota_shared_display,
)
from qdii_limit.metrics import (
    build_share_metrics_map,
    empty_share_metrics,
    load_metrics_store,
)
from qdii_limit.store import LimitArchive, apply_threshold_flags
from qdii_limit.timeutil import today_shanghai
from qdii_limit.watchlist import (
    resolve_watchlist_path,
    threshold_yuan,
    watchlist_codes,
    watchlist_meta,
    watchlist_source,
)

VALID_CHANNELS = {SOURCE_CHANNEL_EM, SOURCE_CHANNEL_AXL}
MODE_THRESHOLD = "threshold"
MODE_ALL = "all"
EMPTY_NO_ARCHIVE = "no_archive"
EMPTY_NO_QUALIFYING = "no_qualifying"

STATUS_PRIORITY = {"qualifying": 0, "insufficient": 1, "paused": 2}
INDEX_TYPE_PRIORITY = ("Nasdaq-100", "S&P 500", "S&P 500 equal-weight")
INDEX_TYPE_LABEL_ZH = {
    "Nasdaq-100": "纳斯达克100",
    "S&P 500": "标普500",
    "S&P 500 equal-weight": "标普500等权",
}
UNLIMITED_SORT_AMOUNT = EM_UNLIMITED_AMOUNT_THRESHOLD
UNKNOWN_SORT_AMOUNT = -1.0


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
    """返回指定日 + 单一渠道的全部归档行（按实时阈值动态计算达标标记）。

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
    return apply_threshold_flags(out).reset_index(drop=True)


def _date_range_from_frame(df: pd.DataFrame, *, source_channel: str) -> dict[str, Optional[str]]:
    if df.empty:
        return {"date_min": None, "date_max": None, "source_channel": source_channel}
    scoped = df[df["source_channel"] == source_channel]
    if scoped.empty:
        return {"date_min": None, "date_max": None, "source_channel": source_channel}
    dates = sorted(scoped["as_of_date"].astype(str).unique().tolist())
    return {
        "date_min": dates[0],
        "date_max": dates[-1],
        "source_channel": source_channel,
    }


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
    return _date_range_from_frame(archive.read_all(), source_channel=channel)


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
    if _agency_paused_flag(row) or not bool(row.get("is_open")):
        return "暂停申购"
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


def _row_to_item(
    row: pd.Series,
    metrics_map: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    agency_paused = _agency_paused_flag(row)
    code = str(row.get("fund_code") or "")
    metric = (metrics_map or {}).get(code) or empty_share_metrics()
    return {
        "as_of_date": str(row.get("as_of_date") or ""),
        "fund_code": code,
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
        "mother_code": metric["mother_code"],
        "mgr_fee": metric["mgr_fee"],
        "trust_fee": metric["trust_fee"],
        "sales_fee": metric["sales_fee"],
        "base_total_fee": metric["base_total_fee"],
        "total_fee": metric["total_fee"],
        "sharpe_3y": metric["sharpe_3y"],
        "sharpe_1y": metric["sharpe_1y"],
        "std_3y": metric["std_3y"],
        "std_1y": metric["std_1y"],
        "track_error": metric["track_error"],
        "track_diff": metric["track_diff"],
        "track_diff_label": metric["track_diff_label"],
        "scale_yi": metric["scale_yi"],
        "composite_score": metric["composite_score"],
        "launch_date": metric["launch_date"],
        "fund_age_years": metric["fund_age_years"],
        "fund_age_display": metric["fund_age_display"],
        "mgr_fee_display": metric["mgr_fee_display"],
        "trust_fee_display": metric["trust_fee_display"],
        "sales_fee_display": metric["sales_fee_display"],
        "base_total_fee_display": metric["base_total_fee_display"],
        "total_fee_display": metric["total_fee_display"],
        "sharpe_3y_display": metric["sharpe_3y_display"],
        "sharpe_1y_display": metric["sharpe_1y_display"],
        "track_error_display": metric["track_error_display"],
        "track_diff_display": metric["track_diff_display"],
        "scale_display": metric["scale_display"],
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


def _limit_sort_amount(row: pd.Series) -> float:
    """日累计限额的可排序金额：暂停申购置为 -1，不限最大，未知最小。

    @param row: 归档行
    @return: 排序用金额（元）
    """
    if _row_kind(row, agency_paused=_agency_paused_flag(row)) == "paused":
        return UNKNOWN_SORT_AMOUNT
    if bool(row.get("limit_unlimited")):
        return UNLIMITED_SORT_AMOUNT
    amount = row.get("limit_amount")
    if amount is None or pd.isna(amount):
        return UNKNOWN_SORT_AMOUNT
    return float(amount)


def _status_priority(row: pd.Series) -> int:
    """申购状态优先级：达标 < 不足 < 暂停。

    @param row: 归档行
    @return: 优先级数字，越小越靠前
    """
    kind = _row_kind(row, agency_paused=_agency_paused_flag(row))
    return STATUS_PRIORITY[kind]


def _index_type_priority(index_type: Any) -> int:
    """指数类型优先级；未列出的类型排在最后。

    @param index_type: 指数类型
    @return: 优先级数字，越小越靠前
    """
    text = str(index_type or "")
    if text in INDEX_TYPE_PRIORITY:
        return INDEX_TYPE_PRIORITY.index(text)
    return len(INDEX_TYPE_PRIORITY)


def _index_type_label(index_type: Any) -> str:
    """指数类型中文展示名。

    @param index_type: 指数类型
    @return: 中文标签
    """
    text = str(index_type or "").strip()
    if not text:
        return "未标注指数"
    return INDEX_TYPE_LABEL_ZH.get(text, text)


def assign_composite_group_ranks(mothers: list[dict[str, Any]]) -> None:
    """按 index_type 分组，仅在组内按综合分降序赋予 group_rank（从 1 起）。

    @param mothers: 母基金四象限条目（原地写入 group_rank）
    @return: None
    """
    buckets: dict[str, list[dict[str, Any]]] = {}
    for mother in mothers:
        key = str(mother.get("index_type") or "")
        buckets.setdefault(key, []).append(mother)

    for group in buckets.values():
        ordered = sorted(
            group,
            key=lambda item: (
                -(
                    float(item["composite_score"])
                    if item.get("composite_score") is not None
                    else -1.0
                ),
                str(item.get("mother_code") or ""),
            ),
        )
        for rank, item in enumerate(ordered, start=1):
            item["group_rank"] = rank


def build_index_groups(mothers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """汇总四象限指数分组元数据（用于页签，禁止跨指数混排）。

    @param mothers: 母基金条目
    @return: 分组列表
    """
    counts: dict[str, int] = {}
    for mother in mothers:
        key = str(mother.get("index_type") or "")
        counts[key] = counts.get(key, 0) + 1

    known = [t for t in INDEX_TYPE_PRIORITY if t in counts]
    extras = sorted(k for k in counts.keys() if k not in INDEX_TYPE_PRIORITY)
    groups: list[dict[str, Any]] = []
    for index_type in known + extras:
        groups.append(
            {
                "index_type": index_type,
                "label": _index_type_label(index_type),
                "count": counts[index_type],
            }
        )
    return groups


def sort_rows_by_priority(
    rows: pd.DataFrame,
    *,
    by_date_desc: bool = False,
) -> pd.DataFrame:
    """按优先级排序：可选日期降序 → 状态分组 → 日累计限额金额降序（不限最前）→ 指数类型 → 基金代码。

    @param rows: 归档行
    @param by_date_desc: 是否先按 as_of_date 降序（历史明细表使用）
    @return: 排序后的 DataFrame（索引已重置）
    """
    if rows.empty:
        return rows
    ordered = rows.copy()
    ordered["_status_priority"] = ordered.apply(_status_priority, axis=1)
    ordered["_limit_sort_amount"] = ordered.apply(_limit_sort_amount, axis=1)
    ordered["_index_priority"] = ordered["index_type"].map(_index_type_priority)
    by_cols = ["_status_priority", "_limit_sort_amount", "_index_priority", "fund_code"]
    asc_flags = [True, False, True, True]
    if by_date_desc:
        by_cols = ["as_of_date", *by_cols]
        asc_flags = [False, *asc_flags]
    ordered = ordered.sort_values(
        by=by_cols,
        ascending=asc_flags,
        kind="mergesort",
    )
    return ordered.reset_index(drop=True)


def _filter_by_query(frame: pd.DataFrame, query: str) -> pd.DataFrame:
    q = str(query or "").strip().lower()
    if not q or frame.empty:
        return frame
    code_match = frame["fund_code"].astype(str).str.lower().str.contains(q, regex=False)
    name_match = frame["fund_name"].astype(str).str.lower().str.contains(q, regex=False)
    return frame[code_match | name_match]


def _build_ranked_items(
    frame: pd.DataFrame,
    *,
    by_date_desc: bool = False,
    metrics_map: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    if frame.empty:
        return []
    resolved_metrics = metrics_map if metrics_map is not None else build_share_metrics_map()
    ordered = sort_rows_by_priority(frame, by_date_desc=by_date_desc)
    items: list[dict[str, Any]] = []
    for rank, (_, row) in enumerate(ordered.iterrows(), start=1):
        item = _row_to_item(row, metrics_map=resolved_metrics)
        item["priority_rank"] = rank
        item["limit_sort_amount"] = _limit_sort_amount(row)
        items.append(item)
    return items


def rows_to_table_items(
    rows: pd.DataFrame,
    *,
    mode: str = MODE_THRESHOLD,
    query: str = "",
    metrics_map: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """组装主表行；默认仅达标，并附带默认排序序号。

    @param rows: 日+渠道行
    @param mode: threshold|all
    @param query: 代码/名称搜索
    @param metrics_map: 可选份额质量指标映射
    @return: 行字典列表（含 priority_rank、limit_sort_amount）
    """
    if mode not in {MODE_THRESHOLD, MODE_ALL}:
        raise ValueError("mode must be threshold or all")
    if rows.empty:
        return []

    frame = apply_threshold_flags(rows)
    if mode == MODE_THRESHOLD:
        frame = frame[frame["is_open"].astype(bool) & frame["meets_threshold_50"].astype(bool)]
    frame = _filter_by_query(frame, query)
    return _build_ranked_items(frame, by_date_desc=False, metrics_map=metrics_map)


def _summarize_history_days(
    scoped: pd.DataFrame,
    *,
    channel: str,
    watchlist_size: int,
) -> list[dict[str, Any]]:
    days: list[dict[str, Any]] = []
    for day, group in scoped.groupby("as_of_date", sort=True):
        meets = int(
            (group["is_open"].astype(bool) & group["meets_threshold_50"].astype(bool)).sum()
        )
        archived_rows = int(len(group))
        coverage_hint = (
            f"归档 {archived_rows}/{watchlist_size}（少于监视清单）"
            if watchlist_size > 0 and archived_rows < watchlist_size
            else None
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
    return days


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
    if not day:
        raise ValueError("as_of_date is required")
    all_df = archive.read_all()
    if all_df.empty:
        rows = all_df
    else:
        rows = all_df[(all_df["as_of_date"] == day) & (all_df["source_channel"] == channel)].copy()
        rows = apply_threshold_flags(rows).reset_index(drop=True)
    codes = watchlist_codes(data_dir=archive.data_dir)
    metrics_map = build_share_metrics_map(data_dir=archive.data_dir, as_of_date=day)
    summary = summarize_day(rows, watchlist_size=len(codes))
    items = rows_to_table_items(rows, mode=mode, query=query, metrics_map=metrics_map)
    date_range = _date_range_from_frame(all_df, source_channel=channel)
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
    metrics_map = build_share_metrics_map(data_dir=archive.data_dir, as_of_date=end)

    if not df.empty:
        scoped = df[
            (df["source_channel"] == channel)
            & (df["as_of_date"] >= start)
            & (df["as_of_date"] <= end)
        ].copy()
        if not scoped.empty:
            scoped = apply_threshold_flags(scoped)
            empty_kind = None
            days = _summarize_history_days(scoped, channel=channel, watchlist_size=watchlist_size)
            detail = (
                scoped[scoped["is_open"].astype(bool) & scoped["meets_threshold_50"].astype(bool)]
                if mode == MODE_THRESHOLD
                else scoped
            )
            detail = _filter_by_query(detail, query)
            items = _build_ranked_items(detail, by_date_desc=True, metrics_map=metrics_map)
            if not items and mode == MODE_THRESHOLD:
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
        "archive_range": _date_range_from_frame(df, source_channel=channel),
    }


_QUADRANT_KIND_RANK = {
    "qualifying": 0,
    "insufficient": 1,
    "paused": 2,
    "no_archive": 3,
}


def build_quadrant_payload(
    archive: LimitArchive,
    *,
    as_of_date: Optional[str] = None,
    source_channel: str = SOURCE_CHANNEL_EM,
) -> dict[str, Any]:
    """组装 24 只被动美股指数母基金四象限视图（渠道强制隔离，联动当日最优份额限额）。

    @param archive: 归档实例
    @param as_of_date: 可选业务日；默认取该渠道最新归档日（无归档时回退上海今日）
    @param source_channel: 东财 | 安鑫乐
    @return: 四象限视图载荷
    """
    channel = require_channel(source_channel)
    all_df = archive.read_all()
    date_range = _date_range_from_frame(all_df, source_channel=channel)

    requested_day = str(as_of_date or "").strip()
    if requested_day:
        day = requested_day
    elif date_range.get("date_max"):
        day = str(date_range["date_max"])
    else:
        day = today_shanghai()

    day_rows_by_code: dict[str, pd.Series] = {}
    if not all_df.empty:
        day_df = all_df[
            (all_df["as_of_date"] == day) & (all_df["source_channel"] == channel)
        ].copy()
        if not day_df.empty:
            day_df = apply_threshold_flags(day_df)
            for _, row in day_df.iterrows():
                code = str(row.get("fund_code") or "").strip().zfill(6)
                if code:
                    day_rows_by_code[code] = row

    metrics_store = load_metrics_store(data_dir=archive.data_dir)
    share_metrics_map = build_share_metrics_map(
        data_dir=archive.data_dir,
        as_of_date=day,
    )
    wl_meta = watchlist_meta(data_dir=archive.data_dir)

    mothers: list[dict[str, Any]] = []
    for mother in metrics_store["funds"]:
        mother_code = mother["mother_code"]
        sibling_codes = [
            c for c in (mother.get("sibling_codes") or []) if c and c != mother_code
        ]
        all_codes = [mother_code] + sibling_codes
        mother_metric = share_metrics_map.get(mother_code) or empty_share_metrics()

        shares: list[dict[str, Any]] = []
        for code in all_codes:
            share_metric = share_metrics_map.get(code) or empty_share_metrics()
            if code in day_rows_by_code:
                row_item = _row_to_item(day_rows_by_code[code], metrics_map=share_metrics_map)
                is_paused = row_item["row_kind"] == "paused"
                limit_sort = -1.0 if is_paused else _limit_sort_amount(day_rows_by_code[code])
                shares.append(
                    {
                        "fund_code": code,
                        "fund_name": row_item["fund_name"] or wl_meta.get(code, {}).get("fund_name", ""),
                        "status_display": row_item["status_display"],
                        "limit_display": "暂停申购" if is_paused else row_item["limit_display"],
                        "limit_amount": None if is_paused else row_item["limit_amount"],
                        "limit_unlimited": False if is_paused else row_item["limit_unlimited"],
                        "limit_sort_amount": limit_sort,
                        "row_kind": row_item["row_kind"],
                        "is_open": row_item["is_open"],
                        "meets_threshold_50": row_item["meets_threshold_50"],
                        "agency_paused": row_item["agency_paused"],
                        "agency_limit_display": row_item["agency_limit_display"],
                        "direct_limit_display": row_item["direct_limit_display"],
                        "sales_fee": share_metric["sales_fee"],
                        "sales_fee_display": share_metric["sales_fee_display"],
                        "total_fee": share_metric["total_fee"],
                        "total_fee_display": share_metric["total_fee_display"],
                    }
                )
            else:
                shares.append(
                    {
                        "fund_code": code,
                        "fund_name": wl_meta.get(code, {}).get("fund_name", ""),
                        "status_display": "未归档",
                        "limit_display": "未归档",
                        "limit_amount": None,
                        "limit_unlimited": False,
                        "limit_sort_amount": -2.0,
                        "row_kind": "no_archive",
                        "is_open": False,
                        "meets_threshold_50": False,
                        "agency_paused": False,
                        "agency_limit_display": "—",
                        "direct_limit_display": "—",
                        "sales_fee": share_metric["sales_fee"],
                        "sales_fee_display": share_metric["sales_fee_display"],
                        "total_fee": share_metric["total_fee"],
                        "total_fee_display": share_metric["total_fee_display"],
                    }
                )

        best_share = min(
            shares,
            key=lambda s: (
                _QUADRANT_KIND_RANK.get(s["row_kind"], 9),
                -float(s["limit_sort_amount"]),
                0 if s["fund_code"] == mother_code else 1,
                s["fund_code"],
            ),
        )

        quota_shared_display = resolve_quota_shared_display(mother_code)
        for share in shares:
            share["quota_shared_display"] = quota_shared_display

        mothers.append(
            {
                "mother_code": mother_code,
                "sibling_codes": sibling_codes,
                "fund_name": mother.get("fund_name") or wl_meta.get(mother_code, {}).get("fund_name", ""),
                "index_type": mother.get("index_type") or wl_meta.get(mother_code, {}).get("index_type", ""),
                "best_code": best_share["fund_code"],
                "best_status_display": best_share["status_display"],
                "best_limit_display": best_share["limit_display"],
                "best_limit_amount": best_share["limit_amount"],
                "best_limit_unlimited": best_share["limit_unlimited"],
                "best_limit_sort_amount": best_share["limit_sort_amount"],
                "best_row_kind": best_share["row_kind"],
                "quota_shared_display": quota_shared_display,
                "shares": shares,
                "mgr_fee": mother_metric["mgr_fee"],
                "trust_fee": mother_metric["trust_fee"],
                "base_total_fee": mother_metric["base_total_fee"],
                "sharpe_3y": mother_metric["sharpe_3y"],
                "sharpe_1y": mother_metric["sharpe_1y"],
                "std_3y": mother_metric["std_3y"],
                "std_1y": mother_metric["std_1y"],
                "track_error": mother_metric["track_error"],
                "track_error_raw": mother_metric["track_error_raw"],
                "track_diff": mother_metric["track_diff"],
                "track_diff_raw": mother_metric["track_diff_raw"],
                "track_diff_label": mother_metric["track_diff_label"],
                "scale_yi": mother_metric["scale_yi"],
                "scale_raw": mother_metric["scale_raw"],
                "composite_score": mother_metric["composite_score"],
                "launch_date": mother_metric["launch_date"],
                "manager": mother_metric["manager"],
                "comment": mother_metric["comment"],
                "mgr_fee_display": mother_metric["mgr_fee_display"],
                "trust_fee_display": mother_metric["trust_fee_display"],
                "base_total_fee_display": mother_metric["base_total_fee_display"],
                "sharpe_3y_display": mother_metric["sharpe_3y_display"],
                "sharpe_1y_display": mother_metric["sharpe_1y_display"],
                "track_error_display": mother_metric["track_error_display"],
                "track_diff_display": mother_metric["track_diff_display"],
                "fund_age_years": mother_metric["fund_age_years"],
                "fund_age_display": mother_metric["fund_age_display"],
                "scale_display": mother_metric["scale_display"],
            }
        )

    assign_composite_group_ranks(mothers)
    index_groups = build_index_groups(mothers)

    mothers.sort(
        key=lambda m: (
            _index_type_priority(m.get("index_type")),
            _QUADRANT_KIND_RANK.get(m["best_row_kind"], 9),
            -float(m["best_limit_sort_amount"]),
            int(m.get("group_rank") or 9999),
            m["mother_code"],
        )
    )

    buyable_mothers = sum(1 for m in mothers if m["best_row_kind"] == "qualifying")
    below_threshold_mothers = sum(1 for m in mothers if m["best_row_kind"] == "insufficient")
    paused_mothers = sum(1 for m in mothers if m["best_row_kind"] == "paused")
    no_archive_mothers = sum(1 for m in mothers if m["best_row_kind"] == "no_archive")
    low_fee_buyable = sum(
        1
        for m in mothers
        if m["best_row_kind"] == "qualifying"
        and m["mgr_fee"] is not None
        and float(m["mgr_fee"]) <= 0.50
    )

    return {
        "as_of_date": day,
        "source_channel": channel,
        "today": today_shanghai(),
        "threshold_yuan": threshold_yuan(),
        "archive_range": date_range,
        "metrics_source": metrics_store["source"],
        "metrics_updated_at": metrics_store["updated_at"],
        "index_groups": index_groups,
        "summary": {
            "total_mothers": len(mothers),
            "buyable_mothers": buyable_mothers,
            "below_threshold_mothers": below_threshold_mothers,
            "paused_mothers": paused_mothers,
            "no_archive_mothers": no_archive_mothers,
            "low_fee_buyable": low_fee_buyable,
        },
        "items": mothers,
    }
