from __future__ import annotations

from qdii_limit.constants import SOURCE_CHANNEL_AXL, SOURCE_CHANNEL_EM
from qdii_limit.normalize import normalize_row
from qdii_limit.store import LimitArchive


def _row(
    *,
    day: str,
    code: str,
    channel: str,
    status: str,
    limit: str,
    name: str = "demo",
) -> dict:
    return normalize_row(
        as_of_date=day,
        fund_code=code,
        fund_name=name,
        status_raw=status,
        limit_raw=limit,
        source_channel=channel,
        fetched_at=f"{day}T20:00:00+08:00",
        prefer_agency=(channel == SOURCE_CHANNEL_AXL),
    )


def test_same_day_rerun_replaces_only_that_day_channel(tmp_archive: LimitArchive) -> None:
    day_a = "2026-11-28"
    day_b = "2026-11-29"

    tmp_archive.upsert_day_channel(
        [
            _row(day=day_a, code="019172", channel=SOURCE_CHANNEL_EM, status="开放申购", limit="不限"),
            _row(day=day_a, code="000834", channel=SOURCE_CHANNEL_EM, status="限大额", limit="10"),
        ],
        as_of_date=day_a,
        source_channel=SOURCE_CHANNEL_EM,
    )
    tmp_archive.upsert_day_channel(
        [
            _row(day=day_b, code="019172", channel=SOURCE_CHANNEL_EM, status="暂停申购", limit="不限"),
        ],
        as_of_date=day_b,
        source_channel=SOURCE_CHANNEL_EM,
    )

    # same-day rerun for day_a / 东财
    tmp_archive.upsert_day_channel(
        [
            _row(day=day_a, code="019172", channel=SOURCE_CHANNEL_EM, status="限大额", limit="50"),
        ],
        as_of_date=day_a,
        source_channel=SOURCE_CHANNEL_EM,
    )

    all_rows = tmp_archive.read_all()
    day_a_em = all_rows[
        (all_rows["as_of_date"] == day_a) & (all_rows["source_channel"] == SOURCE_CHANNEL_EM)
    ]
    day_b_em = all_rows[
        (all_rows["as_of_date"] == day_b) & (all_rows["source_channel"] == SOURCE_CHANNEL_EM)
    ]

    assert len(day_a_em) == 1
    assert day_a_em.iloc[0]["fund_code"] == "019172"
    assert day_a_em.iloc[0]["limit_raw"] == "50"
    assert len(day_b_em) == 1
    assert day_b_em.iloc[0]["status_raw"] == "暂停申购"
