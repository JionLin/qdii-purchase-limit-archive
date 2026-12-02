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


def test_recompute_meets_threshold_uses_given_threshold(tmp_path) -> None:
    archive = LimitArchive(tmp_path)
    base = {
        "fund_name": "demo",
        "status_raw": "限大额",
        "limit_raw": "",
        "source_channel": "东财",
        "source_api": "",
        "source_url": "",
        "fetched_at": "2026-12-01T20:00:00+08:00",
        "meets_threshold_50": False,
    }
    archive.upsert_day_channel(
        [
            {**base, "fund_code": "000001", "limit_amount": 10.0, "limit_unlimited": False, "is_open": True},
            {**base, "fund_code": "000002", "limit_amount": 9.0, "limit_unlimited": False, "is_open": True},
            {**base, "fund_code": "000003", "limit_amount": None, "limit_unlimited": True, "is_open": True},
            {**base, "fund_code": "000004", "limit_amount": 100.0, "limit_unlimited": False, "is_open": False},
        ],
        as_of_date="2026-12-01",
        source_channel="东财",
    )

    assert archive.recompute_meets_threshold(10.0) == 4

    flags = archive.read_all().set_index("fund_code")["meets_threshold_50"].to_dict()
    assert flags == {"000001": True, "000002": False, "000003": True, "000004": False}


def test_upsert_rows_writes_once_across_multiple_days(tmp_path, monkeypatch) -> None:
    archive = LimitArchive(tmp_path)
    calls = 0
    original_write = archive._write_all

    def counting_write(df):
        nonlocal calls
        calls += 1
        return original_write(df)

    monkeypatch.setattr(archive, "_write_all", counting_write)
    rows = [
        normalize_row(
            as_of_date=f"2026-12-0{i}",
            fund_code="019172",
            fund_name="demo",
            status_raw="限大额",
            limit_raw="10",
            source_channel=SOURCE_CHANNEL_AXL,
            fetched_at=f"2026-12-0{i}T20:00:00+08:00",
        )
        for i in (1, 2, 3)
    ]

    written = archive.upsert_rows(rows)

    assert written == 3
    assert calls == 1
    assert len(archive.read_all()) == 3


def test_query_dynamically_applies_threshold(tmp_path) -> None:
    archive = LimitArchive(tmp_path)
    archive.upsert_day_channel(
        [
            {
                "fund_code": "000001",
                "fund_name": "demo",
                "status_raw": "限大额",
                "limit_raw": "20",
                "limit_amount": 20.0,
                "limit_unlimited": False,
                "is_open": True,
                "meets_threshold_50": False,  # 模拟按旧 50 元口径落库
                "source_channel": SOURCE_CHANNEL_AXL,
                "fetched_at": "2026-12-01T20:00:00+08:00",
            }
        ],
        as_of_date="2026-12-01",
        source_channel=SOURCE_CHANNEL_AXL,
    )

    assert len(archive.query(only_open_and_threshold=True, threshold=10.0)) == 1
    assert len(archive.query(only_open_and_threshold=True, threshold=50.0)) == 0
