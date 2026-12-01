from __future__ import annotations

from pathlib import Path

from qdii_limit.constants import SOURCE_CHANNEL_AXL, SOURCE_CHANNEL_EM
from qdii_limit.import_anxinle import import_anxinle_csv
from qdii_limit.normalize import normalize_row
from qdii_limit.store import LimitArchive


def test_import_keeps_anxinle_channel_and_does_not_overwrite_em(
    tmp_archive: LimitArchive,
    anxinle_sample_csv: Path,
) -> None:
    # Seed an East Money row on a different day
    em_day = "2026-08-01"
    tmp_archive.upsert_day_channel(
        [
            normalize_row(
                as_of_date=em_day,
                fund_code="019172",
                fund_name="天弘纳斯达克100指数A",
                status_raw="开放申购",
                limit_raw="不限",
                source_channel=SOURCE_CHANNEL_EM,
                fetched_at=f"{em_day}T21:00:00+08:00",
            )
        ],
        as_of_date=em_day,
        source_channel=SOURCE_CHANNEL_EM,
    )

    stats = import_anxinle_csv(anxinle_sample_csv, archive=tmp_archive)
    assert stats["rows_written"] == 5
    assert stats["unique_codes"] == 4

    all_rows = tmp_archive.read_all()
    axl = all_rows[all_rows["source_channel"] == SOURCE_CHANNEL_AXL]
    em = all_rows[all_rows["source_channel"] == SOURCE_CHANNEL_EM]

    assert not axl.empty
    assert set(axl["source_channel"].unique()) == {SOURCE_CHANNEL_AXL}
    assert len(em) == 1
    assert em.iloc[0]["as_of_date"] == em_day
    assert em.iloc[0]["source_channel"] == SOURCE_CHANNEL_EM

    paused = axl[(axl["as_of_date"] == "2026-07-22") & (axl["fund_code"] == "019172")].iloc[0]
    assert not bool(paused["is_open"])
    assert not bool(paused["meets_threshold_50"])


def test_synthetic_sample_same_day_does_not_overwrite_em(
    tmp_archive: LimitArchive,
    anxinle_sample_csv: Path,
) -> None:
    same_day = "2026-07-21"
    tmp_archive.upsert_day_channel(
        [
            normalize_row(
                as_of_date=same_day,
                fund_code="019172",
                fund_name="天弘纳斯达克100指数A",
                status_raw="开放申购",
                limit_raw="不限",
                source_channel=SOURCE_CHANNEL_EM,
                fetched_at=f"{same_day}T21:00:00+08:00",
            )
        ],
        as_of_date=same_day,
        source_channel=SOURCE_CHANNEL_EM,
    )

    stats = import_anxinle_csv(anxinle_sample_csv, archive=tmp_archive)
    assert stats["rows_written"] == 5
    assert stats["meets_threshold_50"] >= 1

    all_rows = tmp_archive.read_all()
    em = all_rows[
        (all_rows["source_channel"] == SOURCE_CHANNEL_EM)
        & (all_rows["as_of_date"] == same_day)
    ]
    axl = all_rows[
        (all_rows["source_channel"] == SOURCE_CHANNEL_AXL)
        & (all_rows["as_of_date"] == same_day)
    ]
    assert len(em) == 1
    assert em.iloc[0]["status_raw"] == "开放申购"
    assert len(axl) == 3


def test_official_wording_csv_uses_computed_columns_and_warns_if_zero(
    tmp_archive: LimitArchive,
    anxinle_official_csv: Path,
    capsys,
) -> None:
    stats = import_anxinle_csv(anxinle_official_csv, archive=tmp_archive)
    assert stats["rows_written"] == 4
    assert stats["meets_threshold_50"] == 2

    rows = tmp_archive.read_all()
    ok = rows[rows["fund_code"] == "096001"].iloc[0]
    assert bool(ok["is_open"])
    assert float(ok["limit_amount"]) == 50.0
    assert bool(ok["meets_threshold_50"])

    wan = rows[rows["fund_code"] == "019172"].iloc[0]
    assert bool(wan["is_open"])
    assert float(wan["limit_amount"]) == 10000.0

    paused = rows[rows["fund_code"] == "017641"].iloc[0]
    assert not bool(paused["is_open"])

    closed = rows[rows["fund_code"] == "000834"].iloc[0]
    assert not bool(closed["is_open"])


def test_real_wording_without_computed_columns(tmp_archive: LimitArchive) -> None:
    fixture = Path(__file__).resolve().parent / "fixtures" / "anxinle_real_wording_only.csv"
    stats = import_anxinle_csv(fixture, archive=tmp_archive)
    assert stats["rows_written"] == 3
    assert stats["meets_threshold_50"] == 2

    rows = tmp_archive.read_all()
    ok = rows[rows["fund_code"] == "096001"].iloc[0]
    assert bool(ok["is_open"])
    assert float(ok["limit_amount"]) == 50.0
    assert "50" in str(ok["agency_limit"])
    assert "500" in str(ok["direct_limit"])

    paused = rows[rows["fund_code"] == "017641"].iloc[0]
    assert not bool(paused["is_open"])
    assert not bool(paused["meets_threshold_50"])
