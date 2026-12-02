"""查询开放且满足 threshold_yuan 阈值的基金日。"""

from __future__ import annotations

from typing import Iterable, Optional

import pandas as pd

from qdii_limit.store import LimitArchive

DISPLAY_COLUMNS = [
    "as_of_date",
    "fund_code",
    "fund_name",
    "status_raw",
    "limit_raw",
    "limit_amount",
    "limit_unlimited",
    "is_open",
    "meets_threshold_50",
    "source_channel",
    "index_type",
]


def query_open_threshold(
    archive: Optional[LimitArchive] = None,
    *,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    source_channel: Optional[str] = None,
    fund_codes: Optional[Iterable[str]] = None,
) -> pd.DataFrame:
    """查询 is_open 且 meets_threshold_50 的记录，结果含 source_channel。

    @return: DataFrame
    """
    store = archive or LimitArchive()
    df = store.query(
        only_open_and_threshold=True,
        date_from=date_from,
        date_to=date_to,
        source_channel=source_channel,
        fund_codes=fund_codes,
    )
    if df.empty:
        return pd.DataFrame(columns=DISPLAY_COLUMNS)
    cols = [col for col in DISPLAY_COLUMNS if col in df.columns]
    return df[cols].sort_values(
        by=["as_of_date", "source_channel", "fund_code"],
        kind="mergesort",
    ).reset_index(drop=True)
