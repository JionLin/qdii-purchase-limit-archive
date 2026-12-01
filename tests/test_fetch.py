from __future__ import annotations

import pandas as pd
import pytest

from qdii_limit.constants import SOURCE_CHANNEL_EM
from qdii_limit.fetch_em import snapshot_watchlist
from qdii_limit.store import LimitArchive


def test_fetch_sets_source_channel_dongcai(tmp_archive: LimitArchive) -> None:
    def fake_fetch() -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "基金代码": "019172",
                    "基金简称": "天弘纳斯达克100指数A",
                    "申购状态": "开放申购",
                    "日累计限定金额": 1.0e11,
                },
                {
                    "基金代码": "017641",
                    "基金简称": "易方达标普500",
                    "申购状态": "限大额",
                    "日累计限定金额": 50,
                },
                {
                    "基金代码": "999999",
                    "基金简称": "不在清单",
                    "申购状态": "开放申购",
                    "日累计限定金额": 100,
                },
            ]
        )

    written, day = snapshot_watchlist(
        as_of_date="2026-12-01",
        fetch_func=fake_fetch,
        archive=tmp_archive,
    )
    assert day == "2026-12-01"
    assert written == 57

    df = tmp_archive.read_all()
    assert set(df["source_channel"].unique()) == {SOURCE_CHANNEL_EM}
    assert "019172" in set(df["fund_code"])
    assert "999999" not in set(df["fund_code"])
    hit = df[df["fund_code"] == "019172"].iloc[0]
    assert bool(hit["meets_threshold_50"])
    assert bool(hit["limit_unlimited"])


@pytest.mark.live
def test_live_fund_purchase_em_smoke() -> None:
    import akshare as ak

    df = ak.fund_purchase_em()
    assert not df.empty
    assert "基金代码" in df.columns
    assert "日累计限定金额" in df.columns
