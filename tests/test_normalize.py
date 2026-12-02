from __future__ import annotations

from qdii_limit.normalize import (
    infer_is_open,
    meets_threshold,
    normalize_row,
    parse_anxinle_limit_text,
    parse_limit_raw,
)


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


def test_limit_9_below_default_threshold_false() -> None:
    row = normalize_row(
        as_of_date="2026-12-01",
        fund_code="019172",
        fund_name="demo",
        status_raw="限大额",
        limit_raw="9",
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


def test_xiane_shen_gou_is_open_unless_agency_paused() -> None:
    assert infer_is_open("限额申购", prefer_agency=True) is True
    assert infer_is_open("限额申购 ✓公告直核", prefer_agency=True) is True
    assert infer_is_open("暂停申购 ✓公告直核", prefer_agency=True) is False

    open_row = normalize_row(
        as_of_date="2026-12-01",
        fund_code="096001",
        fund_name="大成标普500等权重",
        status_raw="限额申购 ✓公告直核",
        limit_raw="代销 50元 直销 500元 10×",
        source_channel="安鑫乐",
        fetched_at="2026-12-01T20:00:00+08:00",
        prefer_agency=True,
    )
    assert open_row["is_open"] is True
    assert open_row["limit_amount"] == 50.0
    assert open_row["meets_threshold_50"] is True
    assert open_row["agency_limit"] == "50元" or "50" in open_row["agency_limit"]
    assert "500" in open_row["direct_limit"]

    paused_row = normalize_row(
        as_of_date="2026-12-01",
        fund_code="017641",
        fund_name="易方达标普500",
        status_raw="限额申购",
        limit_raw="代销暂停 直销 200元",
        source_channel="安鑫乐",
        fetched_at="2026-12-01T20:00:00+08:00",
        prefer_agency=True,
    )
    assert paused_row["is_open"] is False
    assert paused_row["meets_threshold_50"] is False


def test_parse_one_wan_yuan_and_composite_agency_limit() -> None:
    amount, unlimited, text = parse_limit_raw("1万元")
    assert unlimited is False
    assert amount == 10000.0
    assert text == "1万元"

    parsed = parse_anxinle_limit_text("代销 50元 直销 500元 10×")
    assert parsed["agency_paused"] is False
    assert parsed["agency_amount"] == 50.0
    assert parsed["agency_unlimited"] is False
    assert parsed["direct_amount"] == 500.0

    paused = parse_anxinle_limit_text("代销暂停 直销 200元")
    assert paused["agency_paused"] is True
    assert paused["direct_amount"] == 200.0


def test_official_computed_columns_preferred() -> None:
    row = normalize_row(
        as_of_date="2026-12-01",
        fund_code="096001",
        fund_name="大成标普500等权重",
        status_raw="限额申购",
        limit_raw="代销 50元 直销 500元 10×",
        source_channel="安鑫乐",
        fetched_at="2026-12-01T20:00:00+08:00",
        prefer_agency=True,
        official_limit_amount=50,
        official_is_open=True,
        official_meets_threshold_50=True,
        official_agency_limit_amount=50,
        official_agency_paused=False,
    )
    assert row["is_open"] is True
    assert row["limit_amount"] == 50.0
    assert row["meets_threshold_50"] is True

    paused = normalize_row(
        as_of_date="2026-12-01",
        fund_code="017641",
        fund_name="易方达",
        status_raw="限额申购",
        limit_raw="代销暂停 直销 200元",
        source_channel="安鑫乐",
        fetched_at="2026-12-01T20:00:00+08:00",
        prefer_agency=True,
        official_is_open=False,
        official_meets_threshold_50=False,
        official_agency_paused=True,
    )
    assert paused["is_open"] is False
    assert paused["meets_threshold_50"] is False
