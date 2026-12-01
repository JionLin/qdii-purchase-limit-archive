from __future__ import annotations

from qdii_limit.normalize import meets_threshold, normalize_row, parse_limit_raw


def test_unlimited_when_open_meets_threshold() -> None:
    row = normalize_row(
        as_of_date="2026-12-01",
        fund_code="019172",
        fund_name="demo",
        status_raw="开放申购",
        limit_raw="不限",
        source_channel="东财",
        fetched_at="2026-12-01T20:00:00+08:00",
    )
    assert row["limit_unlimited"] is True
    assert row["is_open"] is True
    assert row["meets_threshold_50"] is True


def test_limit_exactly_50_open_true() -> None:
    row = normalize_row(
        as_of_date="2026-12-01",
        fund_code="019172",
        fund_name="demo",
        status_raw="限大额",
        limit_raw="50",
        source_channel="东财",
        fetched_at="2026-12-01T20:00:00+08:00",
    )
    assert row["is_open"] is True
    assert row["meets_threshold_50"] is True


def test_limit_10_open_false() -> None:
    row = normalize_row(
        as_of_date="2026-12-01",
        fund_code="019172",
        fund_name="demo",
        status_raw="限大额",
        limit_raw="10",
        source_channel="东财",
        fetched_at="2026-12-01T20:00:00+08:00",
    )
    assert row["is_open"] is True
    assert row["meets_threshold_50"] is False


def test_agency_paused_not_open() -> None:
    row = normalize_row(
        as_of_date="2026-12-01",
        fund_code="019172",
        fund_name="demo",
        status_raw="代销暂停",
        limit_raw="不限",
        source_channel="安鑫乐",
        fetched_at="2026-12-01T20:00:00+08:00",
        prefer_agency=True,
    )
    assert row["is_open"] is False
    assert row["meets_threshold_50"] is False


def test_em_numeric_sentinel_is_unlimited() -> None:
    amount, unlimited, _ = parse_limit_raw(1.0e11)
    assert unlimited is True
    assert amount is None
    assert meets_threshold(is_open=True, limit_amount=amount, limit_unlimited=unlimited)
