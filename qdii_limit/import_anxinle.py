"""安鑫乐历史 CSV 导入。

安鑫乐为公告向数据：代销/直销可能分列；主口径取代销。
「代销暂停」视为不可申购。该渠道与东财代销商日累计限额快照不可静默混用。
官方归档若已含 limit_amount / is_open / meets_threshold_50 等计算列，优先采用。

@author jiaolin
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import List, Optional, Set

import pandas as pd

from qdii_limit.constants import SOURCE_CHANNEL_AXL
from qdii_limit.normalize import normalize_row
from qdii_limit.store import LimitArchive
from qdii_limit.timeutil import iso_shanghai
from qdii_limit.watchlist import threshold_yuan, watchlist_codes, watchlist_meta


_DATE_ALIASES = ("as_of_date", "日期", "业务日", "公告日", "trade_date", "day")
_CODE_ALIASES = ("fund_code", "基金代码", "代码")
_NAME_ALIASES = ("fund_name", "基金名称", "基金简称", "名称")
_STATUS_ALIASES = ("status_raw", "申购状态", "状态", "代销状态文案")
_LIMIT_ALIASES = ("limit_raw", "日累计限定金额", "限额", "代销限额文案")
_AGENCY_STATUS_ALIASES = ("agency_status", "代销状态", "代销申购状态")
_AGENCY_LIMIT_ALIASES = ("agency_limit", "代销限额", "代销日累计限额")
_DIRECT_STATUS_ALIASES = ("direct_status", "直销状态", "直销申购状态")
_DIRECT_LIMIT_ALIASES = ("direct_limit", "直销限额", "直销日累计限额")
_CHANNEL_ALIASES = ("source_channel", "获取渠道", "渠道")
_URL_ALIASES = ("source_url", "来源链接", "url")
_FETCHED_ALIASES = ("fetched_at", "抓取时间", "采集时间")
_INDEX_ALIASES = ("index_type", "指数类型")
_OFFICIAL_LIMIT_AMOUNT_ALIASES = ("limit_amount", "限额金额", "日累计限额金额")
_OFFICIAL_IS_OPEN_ALIASES = ("is_open", "是否开放")
_OFFICIAL_MEETS_ALIASES = ("meets_threshold_50", "是否达标", "达标")
_OFFICIAL_AGENCY_AMOUNT_ALIASES = ("agency_limit_amount", "代销限额金额")
_OFFICIAL_AGENCY_PAUSED_ALIASES = ("agency_paused", "代销暂停")


def _resolve_columns(raw: pd.DataFrame) -> dict[str, Optional[str]]:
    return {
        "date": _resolve(raw, _DATE_ALIASES, required=True),
        "code": _resolve(raw, _CODE_ALIASES, required=True),
        "name": _resolve(raw, _NAME_ALIASES, required=False),
        "status": _resolve(raw, _STATUS_ALIASES, required=False),
        "limit": _resolve(raw, _LIMIT_ALIASES, required=False),
        "agency_status": _resolve(raw, _AGENCY_STATUS_ALIASES, required=False),
        "agency_limit": _resolve(raw, _AGENCY_LIMIT_ALIASES, required=False),
        "direct_status": _resolve(raw, _DIRECT_STATUS_ALIASES, required=False),
        "direct_limit": _resolve(raw, _DIRECT_LIMIT_ALIASES, required=False),
        "url": _resolve(raw, _URL_ALIASES, required=False),
        "fetched": _resolve(raw, _FETCHED_ALIASES, required=False),
        "index": _resolve(raw, _INDEX_ALIASES, required=False),
        "official_limit_amount": _resolve(raw, _OFFICIAL_LIMIT_AMOUNT_ALIASES, required=False),
        "official_is_open": _resolve(raw, _OFFICIAL_IS_OPEN_ALIASES, required=False),
        "official_meets": _resolve(raw, _OFFICIAL_MEETS_ALIASES, required=False),
        "official_agency_amount": _resolve(raw, _OFFICIAL_AGENCY_AMOUNT_ALIASES, required=False),
        "official_agency_paused": _resolve(raw, _OFFICIAL_AGENCY_PAUSED_ALIASES, required=False),
    }


def _cell(item: pd.Series, col: Optional[str], default: object = "") -> object:
    return item[col] if col else default


def _normalize_anxinle_item(
    item: pd.Series,
    *,
    cols: dict[str, Optional[str]],
    code: str,
    fund_meta: dict,
    threshold: float,
    default_fetched_at: str,
    source_url: str,
) -> dict:
    agency_status = _cell(item, cols["agency_status"], "")
    agency_limit = _cell(item, cols["agency_limit"], "")
    fetched_val = str(_cell(item, cols["fetched"], "")).strip() or default_fetched_at
    url_val = str(_cell(item, cols["url"], "")).strip() or source_url
    index_val = str(_cell(item, cols["index"], "")).strip() or str(fund_meta.get("index_type") or "")
    name_val = (
        str(item[cols["name"]]).strip()
        if cols["name"]
        else str(fund_meta.get("fund_name") or "")
    )

    return normalize_row(
        as_of_date=_normalize_date(item[cols["date"]]),
        fund_code=code,
        fund_name=name_val,
        status_raw=_cell(item, cols["status"], agency_status),
        limit_raw=_cell(item, cols["limit"], agency_limit),
        # 强制安鑫乐导入入口的渠道语义，避免误标
        source_channel=SOURCE_CHANNEL_AXL,
        fetched_at=fetched_val,
        source_api="anxinle_csv_import",
        source_url=url_val,
        agency_status=agency_status,
        agency_limit=agency_limit,
        direct_status=_cell(item, cols["direct_status"], ""),
        direct_limit=_cell(item, cols["direct_limit"], ""),
        index_type=index_val,
        prefer_agency=True,
        threshold=threshold,
        official_limit_amount=_cell(item, cols["official_limit_amount"], None),
        official_is_open=_cell(item, cols["official_is_open"], None),
        official_meets_threshold_50=_cell(item, cols["official_meets"], None),
        official_agency_limit_amount=_cell(item, cols["official_agency_amount"], None),
        official_agency_paused=_cell(item, cols["official_agency_paused"], None),
    )


def import_anxinle_csv(
    csv_path: Path | str,
    *,
    archive: Optional[LimitArchive] = None,
    only_watchlist: bool = False,
    source_url: str = "",
) -> dict:
    """导入安鑫乐 CSV，按日覆盖「安鑫乐」渠道，不删除其他渠道。

    @param csv_path: CSV 路径
    @param archive: 归档对象
    @param only_watchlist: 仅导入默认监视清单代码
    @param source_url: 可选来源说明
    @return: 统计信息
    """
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(path)

    raw = pd.read_csv(path, dtype=str, keep_default_na=False)
    if raw.empty:
        return {
            "rows_read": 0,
            "rows_written": 0,
            "dates": [],
            "unique_codes": 0,
            "meets_threshold_50": 0,
        }

    store = archive or LimitArchive()
    threshold = threshold_yuan()
    meta = watchlist_meta(data_dir=store.data_dir)
    allowed: Optional[Set[str]] = (
        set(watchlist_codes(data_dir=store.data_dir)) if only_watchlist else None
    )
    default_fetched_at = iso_shanghai()
    cols = _resolve_columns(raw)

    rows: List[dict] = []
    for _, item in raw.iterrows():
        code = str(item[cols["code"]]).strip().zfill(6)
        if allowed is not None and code not in allowed:
            continue
        rows.append(
            _normalize_anxinle_item(
                item,
                cols=cols,
                code=code,
                fund_meta=meta.get(code, {}),
                threshold=threshold,
                default_fetched_at=default_fetched_at,
                source_url=source_url,
            )
        )

    written = store.upsert_rows(rows)
    result_df = pd.DataFrame(rows)
    dates = sorted(result_df["as_of_date"].unique().tolist()) if not result_df.empty else []
    meets = int(result_df["meets_threshold_50"].sum()) if not result_df.empty else 0
    stats = {
        "rows_read": int(len(raw)),
        "rows_written": int(written),
        "dates": dates,
        "date_min": dates[0] if dates else None,
        "date_max": dates[-1] if dates else None,
        "unique_codes": int(result_df["fund_code"].nunique()) if not result_df.empty else 0,
        "meets_threshold_50": meets,
    }
    if written > 0 and meets == 0:
        warning = (
            "警告：已写入 "
            f"{written} 行安鑫乐归档，但 meets_threshold_50=0。"
            "请检查 CSV 是否为官方口径（限额申购 / 代销 50元…），"
            "或是否误把全部代销暂停行导入。"
        )
        stats["warning"] = warning
        print(warning, file=sys.stderr)
    return stats


def _resolve(df: pd.DataFrame, aliases: tuple[str, ...], *, required: bool) -> Optional[str]:
    lower_map = {str(col).strip().lower(): col for col in df.columns}
    for alias in aliases:
        if alias in df.columns:
            return alias
        key = alias.lower()
        if key in lower_map:
            return lower_map[key]
    if required:
        raise KeyError(f"missing required column; tried {aliases}; got {list(df.columns)}")
    return None


def _normalize_date(value: object) -> str:
    text = str(value).strip()
    if not text:
        raise ValueError("empty as_of_date")
    # 2026/07/21 or 20260721
    text = text.replace("/", "-").replace(".", "-")
    if len(text) == 8 and text.isdigit():
        return f"{text[0:4]}-{text[4:6]}-{text[6:8]}"
    return text[:10]
