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
