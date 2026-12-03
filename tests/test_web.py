from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from qdii_limit.constants import SOURCE_CHANNEL_AXL, SOURCE_CHANNEL_EM
from qdii_limit.normalize import normalize_row
from qdii_limit.store import LimitArchive
from qdii_limit.web import create_app
from qdii_limit.web_service import (
    build_day_payload,
    build_history_payload,
    filter_day_channel,
    rows_to_table_items,
    summarize_day,
)


def _row(
    *,
    day: str,
    code: str,
    channel: str,
    status: str,
    limit: str,
    name: str,
    index_type: str = "Nasdaq-100",
    fetched_at: str | None = None,
) -> dict:
    return normalize_row(
        as_of_date=day,
        fund_code=code,
        fund_name=name,
        status_raw=status,
        limit_raw=limit,
        source_channel=channel,
        fetched_at=fetched_at or f"{day}T20:00:00+08:00",
        index_type=index_type,
        prefer_agency=(channel == SOURCE_CHANNEL_AXL),
    )


@pytest.fixture
def seeded_archive(tmp_path: Path) -> LimitArchive:
    archive = LimitArchive(tmp_path / "archive")
    day = "2026-12-01"
    archive.upsert_day_channel(
        [
            _row(
                day=day,
                code="019172",
                channel=SOURCE_CHANNEL_EM,
                status="开放申购",
                limit="不限",
                name="摩根纳斯达克100A",
            ),
            _row(
                day=day,
                code="017641",
                channel=SOURCE_CHANNEL_EM,
                status="限大额",
                limit="9",
                name="易方达标普500",
                index_type="S&P500",
            ),
            _row(
                day=day,
                code="000834",
                channel=SOURCE_CHANNEL_EM,
                status="暂停申购",
                limit="不限",
                name="大成纳斯达克100",
            ),
        ],
        as_of_date=day,
        source_channel=SOURCE_CHANNEL_EM,
    )
    archive.upsert_day_channel(
        [
            _row(
                day=day,
                code="019172",
                channel=SOURCE_CHANNEL_AXL,
                status="代销开放",
                limit="100",
                name="摩根纳斯达克100A",
            ),
            _row(
                day=day,
                code="012414",
                channel=SOURCE_CHANNEL_AXL,
                status="代销暂停",
                limit="不限",
                name="国泰纳斯达克100",
            ),
        ],
        as_of_date=day,
        source_channel=SOURCE_CHANNEL_AXL,
    )
    archive.upsert_day_channel(
        [
            _row(
                day="2026-11-28",
                code="019172",
                channel=SOURCE_CHANNEL_EM,
                status="开放申购",
                limit="50",
                name="摩根纳斯达克100A",
            ),
        ],
        as_of_date="2026-11-28",
        source_channel=SOURCE_CHANNEL_EM,
    )
    return archive


def test_summaries_and_tables_never_mix_channels(seeded_archive: LimitArchive) -> None:
    em_rows = filter_day_channel(
        seeded_archive, as_of_date="2026-12-01", source_channel=SOURCE_CHANNEL_EM
    )
    axl_rows = filter_day_channel(
        seeded_archive, as_of_date="2026-12-01", source_channel=SOURCE_CHANNEL_AXL
    )

    assert set(em_rows["source_channel"].unique()) == {SOURCE_CHANNEL_EM}
    assert set(axl_rows["source_channel"].unique()) == {SOURCE_CHANNEL_AXL}
    assert len(em_rows) == 3
    assert len(axl_rows) == 2

    em_summary = summarize_day(em_rows, watchlist_size=57)
    axl_summary = summarize_day(axl_rows, watchlist_size=57)

    assert em_summary["open_meets_threshold"] == 1
    assert em_summary["open_below_threshold"] == 1
    assert em_summary["paused_or_closed"] == 1
    assert em_summary["archived_rows"] == 3

    assert axl_summary["open_meets_threshold"] == 1
    assert axl_summary["open_below_threshold"] == 0
    assert axl_summary["paused_or_closed"] == 1
    assert axl_summary["archived_rows"] == 2

    # 卡片数字之和等于该渠道归档行数，且不等于两渠道合计
    assert (
        em_summary["open_meets_threshold"]
        + em_summary["open_below_threshold"]
        + em_summary["paused_or_closed"]
        == em_summary["archived_rows"]
    )
    assert em_summary["archived_rows"] + axl_summary["archived_rows"] == 5


def test_default_listing_is_threshold_only(seeded_archive: LimitArchive) -> None:
    payload = build_day_payload(
        seeded_archive,
        as_of_date="2026-12-01",
        source_channel=SOURCE_CHANNEL_EM,
        mode="threshold",
    )
    codes = {item["fund_code"] for item in payload["items"]}
    assert codes == {"019172"}
    assert all(item["meets_threshold_50"] for item in payload["items"])
    assert all(item["source_channel"] == SOURCE_CHANNEL_EM for item in payload["items"])

    all_payload = build_day_payload(
        seeded_archive,
        as_of_date="2026-12-01",
        source_channel=SOURCE_CHANNEL_EM,
        mode="all",
    )
    assert {item["fund_code"] for item in all_payload["items"]} == {
        "000834",
        "017641",
        "019172",
    }


def test_history_requires_single_channel(seeded_archive: LimitArchive) -> None:
    history = build_history_payload(
        seeded_archive,
        date_from="2026-11-01",
        date_to="2026-12-01",
        source_channel=SOURCE_CHANNEL_EM,
    )
    assert history["source_channel"] == SOURCE_CHANNEL_EM
    days = {item["as_of_date"]: item for item in history["days"]}
    assert days["2026-12-01"]["open_meets_threshold"] == 1
    assert days["2026-11-28"]["open_meets_threshold"] == 1
    assert all(item["source_channel"] == SOURCE_CHANNEL_EM for item in history["days"])
    assert "items" in history
    assert {item["as_of_date"] for item in history["items"]} == {
        "2026-11-28",
        "2026-12-01",
    }
    assert all(item["source_channel"] == SOURCE_CHANNEL_EM for item in history["items"])
    assert all(item["meets_threshold_50"] for item in history["items"])
    assert all(item["is_open"] for item in history["items"])

    with pytest.raises(ValueError):
        build_history_payload(
            seeded_archive,
            date_from="2026-11-01",
            date_to="2026-12-01",
            source_channel="",
        )


def test_history_items_mode_all_and_empty_states(seeded_archive: LimitArchive) -> None:
    threshold = build_history_payload(
        seeded_archive,
        date_from="2026-12-01",
        date_to="2026-12-01",
        source_channel=SOURCE_CHANNEL_AXL,
        mode="threshold",
    )
    assert len(threshold["days"]) == 1
    assert threshold["days"][0]["archived_rows"] == 2
    assert threshold["days"][0]["open_meets_threshold"] == 1
    assert {item["fund_code"] for item in threshold["items"]} == {"019172"}
    assert threshold["empty_kind"] is None

    all_rows = build_history_payload(
        seeded_archive,
        date_from="2026-12-01",
        date_to="2026-12-01",
        source_channel=SOURCE_CHANNEL_AXL,
        mode="all",
    )
    assert {item["fund_code"] for item in all_rows["items"]} == {"012414", "019172"}

    no_archive = build_history_payload(
        seeded_archive,
        date_from="2020-01-01",
        date_to="2020-01-31",
        source_channel=SOURCE_CHANNEL_EM,
    )
    assert no_archive["days"] == []
    assert no_archive["items"] == []
    assert no_archive["empty_kind"] == "no_archive"

    # Seed a day with archive but zero qualifying rows.
    seeded_archive.upsert_day_channel(
        [
            _row(
                day="2026-10-01",
                code="012414",
                channel=SOURCE_CHANNEL_AXL,
                status="代销暂停",
                limit="不限",
                name="国泰纳斯达克100",
            )
        ],
        as_of_date="2026-10-01",
        source_channel=SOURCE_CHANNEL_AXL,
    )
    no_qualify = build_history_payload(
        seeded_archive,
        date_from="2026-10-01",
        date_to="2026-10-01",
        source_channel=SOURCE_CHANNEL_AXL,
        mode="threshold",
    )
    assert len(no_qualify["days"]) == 1
    assert no_qualify["days"][0]["archived_rows"] == 1
    assert no_qualify["days"][0]["open_meets_threshold"] == 0
    assert no_qualify["items"] == []
    assert no_qualify["empty_kind"] == "no_qualifying"


def test_search_filters_by_code_or_name(seeded_archive: LimitArchive) -> None:
    rows = filter_day_channel(
        seeded_archive, as_of_date="2026-12-01", source_channel=SOURCE_CHANNEL_EM
    )
    by_code = rows_to_table_items(rows, mode="all", query="017641")
    assert [item["fund_code"] for item in by_code] == ["017641"]
    by_name = rows_to_table_items(rows, mode="all", query="大成")
    assert [item["fund_code"] for item in by_name] == ["000834"]


def test_health_and_html_routes(tmp_path: Path) -> None:
    app = create_app(tmp_path / "web-data")
    client = TestClient(app)

    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert "qdii" in body["service"]

    home = client.get("/")
    assert home.status_code == 200
    assert "text/html" in home.headers["content-type"]
    assert "场外申购限额" in home.text
    assert "东财" in home.text
    assert "安鑫乐" in home.text


def test_day_api_channel_isolation_and_default_mode(seeded_archive: LimitArchive) -> None:
    app = create_app(seeded_archive.data_dir)
    client = TestClient(app)

    em = client.get("/api/day", params={"as_of_date": "2026-12-01", "channel": "东财"})
    assert em.status_code == 200
    em_body = em.json()
    assert em_body["source_channel"] == "东财"
    assert em_body["mode"] == "threshold"
    assert em_body["summary"]["open_meets_threshold"] == 1
    assert em_body["summary"]["open_below_threshold"] == 1
    assert em_body["summary"]["paused_or_closed"] == 1
    assert {item["fund_code"] for item in em_body["items"]} == {"019172"}

    axl = client.get("/api/day", params={"as_of_date": "2026-12-01", "channel": "安鑫乐"})
    assert axl.status_code == 200
    axl_body = axl.json()
    assert axl_body["source_channel"] == "安鑫乐"
    assert axl_body["summary"]["archived_rows"] == 2
    assert all(item["source_channel"] == "安鑫乐" for item in axl_body["items"])

    mixed = client.get("/api/day", params={"as_of_date": "2026-12-01", "channel": "全部"})
    assert mixed.status_code == 400

    history = client.get(
        "/api/history",
        params={
            "date_from": "2026-11-01",
            "date_to": "2026-12-01",
            "channel": "东财",
        },
    )
    assert history.status_code == 200
    history_body = history.json()
    assert all(day["source_channel"] == "东财" for day in history_body["days"])
    assert "items" in history_body
    assert history_body["item_count"] == len(history_body["items"])
    assert all(item["source_channel"] == "东财" for item in history_body["items"])
    assert all("fund_code" in item and "as_of_date" in item for item in history_body["items"])

    missing_channel = client.get(
        "/api/history",
        params={"date_from": "2026-11-01", "date_to": "2026-12-01"},
    )
    assert missing_channel.status_code == 422


def test_history_default_range_helpers_avoid_utc_shift() -> None:
    """前端不得用 toISOString().slice(0,10) 推算上海日历日。"""
    app_js = (Path(__file__).resolve().parents[1] / "static" / "app.js").read_text(
        encoding="utf-8"
    )
    assert "toISOString().slice(0, 10)" not in app_js
    assert "toISOString().slice(0,10)" not in app_js
    assert "Asia/Shanghai" in app_js or "formatShanghaiDate" in app_js
    assert "archive_range" in app_js or "全部已归档" in (
        Path(__file__).resolve().parents[1] / "static" / "index.html"
    ).read_text(encoding="utf-8")


def test_watchlist_local_override_api(tmp_path: Path) -> None:
    data_dir = tmp_path / "wl-data"
    app = create_app(data_dir)
    client = TestClient(app)

    before = client.get("/api/watchlist")
    assert before.status_code == 200
    assert before.json()["source"] == "committed"
    assert before.json()["count"] == 57

    saved = client.put("/api/watchlist", json={"codes": ["019172", "017641", "019172"]})
    assert saved.status_code == 200
    body = saved.json()
    assert body["codes"] == ["019172", "017641"]
    assert body["source"] == "local_override"
    assert (data_dir / "watchlist.local.yaml").exists()

    again = client.get("/api/watchlist")
    assert again.json()["codes"] == ["019172", "017641"]


def test_day_table_default_priority_status_amount_index_code(tmp_path: Path) -> None:
    archive = LimitArchive(tmp_path / "priority")
    day = "2026-12-01"
    archive.upsert_day_channel(
        [
            _row(day=day, code="000001", channel=SOURCE_CHANNEL_EM, status="暂停申购", limit="不限", name="暂停不限"),
            _row(day=day, code="000002", channel=SOURCE_CHANNEL_EM, status="限大额", limit="9", name="不足9元"),
            _row(day=day, code="000003", channel=SOURCE_CHANNEL_EM, status="开放申购", limit="100", name="开放100"),
            _row(day=day, code="000004", channel=SOURCE_CHANNEL_EM, status="开放申购", limit="不限", name="开放不限"),
            _row(day=day, code="000005", channel=SOURCE_CHANNEL_EM, status="限大额", limit="50", name="标普50", index_type="S&P 500"),
            _row(day=day, code="000006", channel=SOURCE_CHANNEL_EM, status="限大额", limit="50", name="纳指50"),
        ],
        as_of_date=day,
        source_channel=SOURCE_CHANNEL_EM,
    )
    rows = filter_day_channel(archive, as_of_date=day, source_channel=SOURCE_CHANNEL_EM)

    items = rows_to_table_items(rows, mode="all")

    assert [item["fund_code"] for item in items] == [
        "000004",
        "000003",
        "000006",
        "000005",
        "000002",
        "000001",
    ]
    assert [item["priority_rank"] for item in items] == [1, 2, 3, 4, 5, 6]
    assert items[0]["limit_sort_amount"] > items[1]["limit_sort_amount"]


def test_history_items_sorted_by_date_desc_then_priority(tmp_path: Path) -> None:
    archive = LimitArchive(tmp_path / "hist-priority")
    archive.upsert_day_channel(
        [
            _row(day="2026-12-01", code="000001", channel=SOURCE_CHANNEL_EM, status="限大额", limit="10", name="旧10"),
            _row(day="2026-12-01", code="000002", channel=SOURCE_CHANNEL_EM, status="限大额", limit="50", name="旧50"),
        ],
        as_of_date="2026-12-01",
        source_channel=SOURCE_CHANNEL_EM,
    )
    archive.upsert_day_channel(
        [
            _row(day="2026-12-02", code="000003", channel=SOURCE_CHANNEL_EM, status="限大额", limit="10", name="新10"),
            _row(day="2026-12-02", code="000004", channel=SOURCE_CHANNEL_EM, status="开放申购", limit="不限", name="新不限"),
            _row(day="2026-12-02", code="000005", channel=SOURCE_CHANNEL_EM, status="限大额", limit="50", name="新50"),
        ],
        as_of_date="2026-12-02",
        source_channel=SOURCE_CHANNEL_EM,
    )

    history = build_history_payload(
        archive,
        date_from="2026-12-01",
        date_to="2026-12-02",
        source_channel=SOURCE_CHANNEL_EM,
        mode="threshold",
    )

    assert [(i["as_of_date"], i["fund_code"]) for i in history["items"]] == [
        ("2026-12-02", "000004"),
        ("2026-12-02", "000005"),
        ("2026-12-02", "000003"),
        ("2026-12-01", "000002"),
        ("2026-12-01", "000001"),
    ]


def test_web_views_dynamically_evaluate_threshold_over_stored_flag(tmp_path: Path) -> None:
    archive = LimitArchive(tmp_path / "dyn-threshold")
    archive.upsert_day_channel(
        [
            {
                "fund_code": "019172",
                "fund_name": "摩根纳指",
                "status_raw": "限额申购",
                "limit_raw": "代销 20元",
                "limit_amount": 20.0,
                "limit_unlimited": False,
                "is_open": True,
                "meets_threshold_50": False,  # 模拟安鑫乐官方 50 元旧列
                "source_channel": SOURCE_CHANNEL_AXL,
                "fetched_at": "2026-12-01T20:00:00+08:00",
                "index_type": "Nasdaq-100",
            }
        ],
        as_of_date="2026-12-01",
        source_channel=SOURCE_CHANNEL_AXL,
    )

    day_view = build_day_payload(
        archive, as_of_date="2026-12-01", source_channel=SOURCE_CHANNEL_AXL, mode="threshold"
    )
    hist_view = build_history_payload(
        archive,
        date_from="2026-12-01",
        date_to="2026-12-01",
        source_channel=SOURCE_CHANNEL_AXL,
        mode="threshold",
    )

    assert day_view["summary"]["open_meets_threshold"] == 1
    assert [i["fund_code"] for i in day_view["items"]] == ["019172"]
    assert hist_view["days"][0]["open_meets_threshold"] == 1
    assert [i["fund_code"] for i in hist_view["items"]] == ["019172"]


def test_api_meta_exposes_startup_fetch_state(tmp_path: Path) -> None:
    app = create_app(tmp_path / "meta-state")
    client = TestClient(app)
    resp = client.get("/api/meta")
    assert resp.status_code == 200
    body = resp.json()
    assert "startup_fetch" in body
    assert body["startup_fetch"]["status"] == "idle"
