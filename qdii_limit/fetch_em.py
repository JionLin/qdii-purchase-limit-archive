"""东财 / AkShare fund_purchase_em 日快照。"""

from __future__ import annotations

from typing import Callable, List, Optional

import pandas as pd

from qdii_limit.constants import (
    SOURCE_API_EM,
    SOURCE_CHANNEL_EM,
    SOURCE_URL_EM,
)
from qdii_limit.normalize import normalize_row
from qdii_limit.store import LimitArchive
from qdii_limit.timeutil import iso_shanghai, today_shanghai
from qdii_limit.watchlist import threshold_yuan, watchlist_codes, watchlist_meta


FetchFunc = Callable[[], pd.DataFrame]


def default_fetch_purchase_em() -> pd.DataFrame:
    """调用 AkShare 拉取全市场申购状态。

    @return: 原始 DataFrame
    """
    import akshare as ak

    return ak.fund_purchase_em()


def snapshot_watchlist(
    *,
    as_of_date: Optional[str] = None,
    fetch_func: Optional[FetchFunc] = None,
    archive: Optional[LimitArchive] = None,
) -> tuple[int, str]:
    """抓取监视清单并按「东财」渠道 upsert 当日行。

    @param as_of_date: 业务日，默认上海今日
    @param fetch_func: 可注入的拉取函数（测试用）
    @param archive: 归档对象
    @return: (写入行数, as_of_date)
    """
    day = as_of_date or today_shanghai()
    store = archive or LimitArchive()
    codes = watchlist_codes(data_dir=store.data_dir)
    meta = watchlist_meta(data_dir=store.data_dir)
    threshold = threshold_yuan()
    fetched_at = iso_shanghai()

    raw = (fetch_func or default_fetch_purchase_em)()
    if raw is None or raw.empty:
        raise RuntimeError("fund_purchase_em returned empty dataframe")

    code_col = _find_column(raw, ("基金代码", "fund_code"))
    name_col = _find_column(raw, ("基金简称", "基金名称", "fund_name"))
    status_col = _find_column(raw, ("申购状态", "status_raw", "purchase_status"))
    limit_col = _find_column(raw, ("日累计限定金额", "limit_raw", "daily_limit"))

    frame = raw.copy()
    frame["_code"] = frame[code_col].astype(str).str.zfill(6)
    wanted = set(codes)
    subset = frame[frame["_code"].isin(wanted)]

    rows: List[dict] = []
    for _, item in subset.iterrows():
        code = str(item["_code"])
        fund_meta = meta.get(code, {})
        fund_name = str(item.get(name_col) or fund_meta.get("fund_name") or "")
        rows.append(
            normalize_row(
                as_of_date=day,
                fund_code=code,
                fund_name=fund_name,
                status_raw=item.get(status_col),
                limit_raw=item.get(limit_col),
                source_channel=SOURCE_CHANNEL_EM,
                fetched_at=fetched_at,
                source_api=SOURCE_API_EM,
                source_url=SOURCE_URL_EM,
                index_type=str(fund_meta.get("index_type") or ""),
                prefer_agency=False,
                threshold=threshold,
            )
        )

    # 监视清单中东财未返回的代码也落档，便于察觉缺失
    present = {row["fund_code"] for row in rows}
    for code in codes:
        if code in present:
            continue
        fund_meta = meta.get(code, {})
        rows.append(
            normalize_row(
                as_of_date=day,
                fund_code=code,
                fund_name=str(fund_meta.get("fund_name") or ""),
                status_raw="未在东财申购状态表中找到",
                limit_raw="",
                source_channel=SOURCE_CHANNEL_EM,
                fetched_at=fetched_at,
                source_api=SOURCE_API_EM,
                source_url=SOURCE_URL_EM,
                index_type=str(fund_meta.get("index_type") or ""),
                prefer_agency=False,
                threshold=threshold,
            )
        )

    written = store.upsert_day_channel(
        rows,
        as_of_date=day,
        source_channel=SOURCE_CHANNEL_EM,
    )
    return written, day


def has_em_snapshot_for_day(archive: LimitArchive, as_of_date: str) -> bool:
    """判断某业务日是否已有东财归档行。

    @param archive: 归档对象
    @param as_of_date: 业务日 YYYY-MM-DD
    @return: 已存在东财行时为 True
    """
    df = archive.read_all()
    if df.empty:
        return False
    is_same_day_em = (df["as_of_date"] == as_of_date) & (df["source_channel"] == SOURCE_CHANNEL_EM)
    return bool(is_same_day_em.any())


def fetch_today_if_missing(
    archive: LimitArchive,
    *,
    fetch_func: Optional[FetchFunc] = None,
) -> Optional[tuple[int, str]]:
    """若上海今日尚无东财归档则抓取一次，已有则跳过。

    @param archive: 归档对象
    @param fetch_func: 可注入的拉取函数（测试用）
    @return: 未跳过时为 (写入行数, 业务日)；已跳过时为 None
    """
    today = today_shanghai()
    if has_em_snapshot_for_day(archive, today):
        return None
    return snapshot_watchlist(as_of_date=today, fetch_func=fetch_func, archive=archive)


def _find_column(df: pd.DataFrame, candidates: tuple[str, ...]) -> str:
    for name in candidates:
        if name in df.columns:
            return name
    raise KeyError(f"none of columns found: {candidates}; got {list(df.columns)}")
