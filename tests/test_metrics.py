from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from qdii_limit import cli
from qdii_limit.constants import (
    SOURCE_CHANNEL_AXL,
    SOURCE_CHANNEL_EM,
    resolve_quota_shared_display,
)
from qdii_limit.web_service import build_quadrant_payload
from qdii_limit import metrics as metrics_mod
from qdii_limit.metrics import (
    build_share_metrics_map,
    compute_fund_age,
    fetch_single_mother_metrics,
    load_metrics_store,
    parse_jbgk_html,
    parse_jjfl_html,
    parse_launch_date,
    parse_tsdata_html,
    refresh_all_metrics,
)
from qdii_limit.normalize import normalize_row
from qdii_limit.store import LimitArchive
from qdii_limit.watchlist import watchlist_codes
from qdii_limit.web import create_app


def _make_row(
    *,
    day: str,
    code: str,
    channel: str,
    status: str,
    limit: str,
    name: str,
    index_type: str = "Nasdaq-100",
) -> dict:
    return normalize_row(
        as_of_date=day,
        fund_code=code,
        fund_name=name,
        status_raw=status,
        limit_raw=limit,
        source_channel=channel,
        fetched_at=f"{day}T20:00:00+08:00",
        index_type=index_type,
        prefer_agency=(channel == SOURCE_CHANNEL_AXL),
    )


def test_seed_covers_exact_57_watchlist_codes() -> None:
    store = load_metrics_store()
    funds = store["funds"]
    assert store["source"] == "seed"
    assert len(funds) == 24

    covered: list[str] = []
    for fund in funds:
        covered.append(fund["mother_code"])
        covered.extend(fund.get("sibling_codes") or [])

    assert len(covered) == 57
    assert len(set(covered)) == 57
    assert set(covered) == set(watchlist_codes())

    share_map = build_share_metrics_map()
    assert set(share_map.keys()) == set(watchlist_codes())
    assert share_map["016452"]["sales_fee"] == 0.0
    assert share_map["016453"]["sales_fee"] == 0.1


def test_parse_f10_html_parsers() -> None:
    jjfl_a = """
    <table>
      <tr><th>管理费率</th><td>0.50%（每年）</td></tr>
      <tr><th>托管费率</th><td>0.15%（每年）</td></tr>
      <tr><th>销售服务费率</th><td>--</td></tr>
    </table>
    """
    jjfl_c = """
    <table>
      <tr><th>管理费率</th><td>0.50%（每年）</td></tr>
      <tr><th>销售服务费率</th><td>0.25%（每年）</td></tr>
    </table>
    """
    assert parse_jjfl_html(jjfl_a) == {
        "mgr_fee": 0.5,
        "trust_fee": 0.15,
        "sales_fee": 0.0,
    }
    assert parse_jjfl_html(jjfl_c)["sales_fee"] == 0.25

    tsdata_html = """
    <table>
      <tr><th>指标</th><th>近1年</th><th>近2年</th><th>近3年</th></tr>
      <tr><td>标准差</td><td>22.17%</td><td>21.10%</td><td>20.62%</td></tr>
      <tr><td>夏普比率</td><td>-0.14</td><td>0.40</td><td>0.56</td></tr>
      <tr><td>跟踪指数</td><td>纳斯达克100指数</td><td>--</td><td>--</td></tr>
      <tr><td>跟踪误差</td><td>1.48%</td><td>1.52%</td><td>1.60%</td></tr>
    </table>
    """
    ts = parse_tsdata_html(tsdata_html)
    assert ts["std_1y"] == 22.17
    assert ts["std_3y"] == 20.62
    assert ts["sharpe_1y"] == -0.14
    assert ts["sharpe_3y"] == 0.56
    assert ts["track_error"] == 1.48
    assert ts["track_error_raw"] == "1.48%"

    jbgk_html = """
    <table>
      <tr><th>成立日期/规模</th><td>2023年04月20日 / 61.25亿元</td><th>基金经理</th><td>张三、李四</td></tr>
    </table>
    """
    gk = parse_jbgk_html(jbgk_html)
    assert gk["launch_date"] == "2023-04-20"
    assert gk["scale_yi"] == 61.25
    assert gk["manager"] == "张三"


def test_f10_base_url_uses_https() -> None:
    """东财 F10 明文 http 会 500/不稳定；刷新必须走 https。"""
    assert metrics_mod._F10_BASE_URL.startswith("https://")
    assert "fundf10.eastmoney.com" in metrics_mod._F10_BASE_URL


def test_fetch_single_mother_metrics_requests_https_urls() -> None:
    seen: list[str] = []

    def mock_http_get(url: str) -> str:
        seen.append(url)
        if "jjfl_" in url:
            return (
                "<tr><th>管理费率</th><td>0.50%</td>"
                "<th>托管费率</th><td>0.15%</td>"
                "<th>销售服务费率</th><td>--</td></tr>"
            )
        if "tsdata_" in url:
            return (
                "<table><tr><td>标准差</td><td>19.1%</td><td>20.0%</td><td>18.5%</td></tr>"
                "<tr><td>夏普比率</td><td>0.12</td><td>0.45</td><td>0.68</td></tr>"
                "<tr><td>年化跟踪误差</td><td>1.22%</td></tr></table>"
            )
        if "jbgk_" in url:
            return (
                "<table><tr><th>成立日期/规模</th>"
                "<td>2022年11月29日 / 66.80亿元</td>"
                "<th>基金经理</th><td>王五</td></tr></table>"
            )
        raise RuntimeError(f"unexpected url: {url}")

    mother = {
        "mother_code": "016452",
        "fund_name": "南方纳斯达克100指数发起A",
        "sibling_codes": ["016453"],
        "sales_fee_by_code": {"016452": 0.0, "016453": 0.1},
        "mgr_fee": 0.5,
        "trust_fee": 0.15,
        "launch_date": "—",
        "track_diff": None,
    }
    updated = fetch_single_mother_metrics(mother, http_get=mock_http_get)
    assert updated["launch_date"] == "2022-11-29"
    assert seen
    assert all(u.startswith("https://fundf10.eastmoney.com/") for u in seen)
    assert any("jbgk_016452.html" in u for u in seen)
    assert any("jjfl_016453.html" in u for u in seen)


def test_refresh_all_metrics_writes_local_override_atomically(tmp_path: Path) -> None:
    seen: list[str] = []

    def mock_http_get(url: str) -> str:
        seen.append(url)
        if "jjfl_016452" in url:
            return "<tr><th>管理费率</th><td>0.45%</td><th>托管费率</th><td>0.12%</td><th>销售服务费率</th><td>--</td></tr>"
        if "jjfl_016453" in url:
            return "<tr><th>销售服务费率</th><td>0.18%</td></tr>"
        if "tsdata_016452" in url:
            return "<table><tr><td>标准差</td><td>19.1%</td><td>20.0%</td><td>18.5%</td></tr><tr><td>夏普比率</td><td>0.12</td><td>0.45</td><td>0.68</td></tr><tr><td>跟踪指数误差</td><td>1.22%</td></tr></table>"
        if "jbgk_016452" in url:
            return "<table><tr><th>成立日期/规模</th><td>2022年11月29日 / 66.80亿元</td><th>基金经理</th><td>王五</td></tr></table>"
        raise RuntimeError("offline mock fallback")

    summary = refresh_all_metrics(data_dir=tmp_path, http_get=mock_http_get, max_workers=2)
    assert summary["ok"] is True
    assert summary["count"] == 24
    assert (tmp_path / "fund_metrics.json").exists()
    assert seen
    assert all(u.startswith("https://fundf10.eastmoney.com/") for u in seen)

    # 仅本地覆盖生效，仓库默认 seed 不受影响
    local_store = load_metrics_store(data_dir=tmp_path)
    assert local_store["source"] == "local_override"
    seed_store = load_metrics_store()
    assert seed_store["source"] == "seed"

    local_map = build_share_metrics_map(data_dir=tmp_path)
    assert local_map["016452"]["mgr_fee"] == 0.45
    assert local_map["016452"]["trust_fee"] == 0.12
    assert local_map["016452"]["sharpe_3y"] == 0.68
    assert local_map["016452"]["track_error"] == 1.22
    assert local_map["016452"]["scale_yi"] == 66.8
    assert local_map["016452"]["launch_date"] == "2022-11-29"
    assert local_map["016452"]["fund_age_display"] != "—"
    assert "2022-11-29" in local_map["016452"]["fund_age_display"]
    assert local_map["016453"]["sales_fee"] == 0.18
    assert local_map["016453"]["total_fee"] == 0.75


def test_day_and_history_payloads_include_quality_metrics(tmp_path: Path) -> None:
    archive = LimitArchive(tmp_path / "arch")
    day = "2026-12-02"
    archive.upsert_day_channel(
        [
            _make_row(
                day=day,
                code="016452",
                channel=SOURCE_CHANNEL_EM,
                status="限大额",
                limit="10",
                name="南方纳斯达克100A",
            ),
            _make_row(
                day=day,
                code="016453",
                channel=SOURCE_CHANNEL_EM,
                status="限大额",
                limit="10",
                name="南方纳斯达克100C",
            ),
            _make_row(
                day=day,
                code="999999",
                channel=SOURCE_CHANNEL_EM,
                status="开放申购",
                limit="100",
                name="未知测试基金",
            ),
        ],
        as_of_date=day,
        source_channel=SOURCE_CHANNEL_EM,
    )

    client = TestClient(create_app(archive.data_dir))
    day_resp = client.get("/api/day", params={"as_of_date": day, "channel": SOURCE_CHANNEL_EM})
    assert day_resp.status_code == 200
    items_by_code = {i["fund_code"]: i for i in day_resp.json()["items"]}

    assert items_by_code["016452"]["mgr_fee"] == 0.5
    assert items_by_code["016452"]["sales_fee"] == 0.0
    assert items_by_code["016452"]["total_fee"] == 0.65
    assert items_by_code["016453"]["sales_fee"] == 0.1
    assert items_by_code["016453"]["total_fee"] == 0.75
    assert items_by_code["016452"]["track_error"] == 1.48

    # 未知代码优雅降级
    assert items_by_code["999999"]["mgr_fee"] is None
    assert items_by_code["999999"]["mgr_fee_display"] == "—"
    assert items_by_code["999999"]["sharpe_3y_display"] == "—"

    hist_resp = client.get(
        "/api/history",
        params={"date_from": day, "date_to": day, "channel": SOURCE_CHANNEL_EM},
    )
    assert hist_resp.status_code == 200
    hist_by_code = {i["fund_code"]: i for i in hist_resp.json()["items"]}
    assert hist_by_code["016452"]["track_error_display"] == "1.48%"


def test_quadrant_api_channel_isolation_and_best_share_limit(tmp_path: Path) -> None:
    archive = LimitArchive(tmp_path / "quad")
    day_em = "2026-12-02"
    day_axl = "2026-12-01"
    archive.upsert_day_channel(
        [
            # 母基金 A 暂停，但 C 类限额 50 元（最宽松应选中 C 类 016453）
            _make_row(
                day=day_em,
                code="016452",
                channel=SOURCE_CHANNEL_EM,
                status="暂停申购",
                limit="不限",
                name="南方纳斯达克100A",
            ),
            _make_row(
                day=day_em,
                code="016453",
                channel=SOURCE_CHANNEL_EM,
                status="限大额",
                limit="50",
                name="南方纳斯达克100C",
            ),
            _make_row(
                day=day_em,
                code="017641",
                channel=SOURCE_CHANNEL_EM,
                status="限大额",
                limit="10",
                name="摩根标普500A",
                index_type="S&P 500",
            ),
        ],
        as_of_date=day_em,
        source_channel=SOURCE_CHANNEL_EM,
    )
    archive.upsert_day_channel(
        [
            _make_row(
                day=day_axl,
                code="016452",
                channel=SOURCE_CHANNEL_AXL,
                status="代销暂停",
                limit="不限",
                name="南方纳斯达克100A",
            ),
        ],
        as_of_date=day_axl,
        source_channel=SOURCE_CHANNEL_AXL,
    )

    client = TestClient(create_app(archive.data_dir))
    bad = client.get("/api/quadrant", params={"channel": "全部"})
    assert bad.status_code == 400

    em_resp = client.get("/api/quadrant", params={"channel": SOURCE_CHANNEL_EM})
    assert em_resp.status_code == 200
    em_body = em_resp.json()
    assert em_body["as_of_date"] == day_em
    assert em_body["source_channel"] == SOURCE_CHANNEL_EM
    assert em_body["summary"]["total_mothers"] == 24
    assert em_body["summary"]["buyable_mothers"] == 2

    em_mothers = {m["mother_code"]: m for m in em_body["items"]}
    assert em_mothers["016452"]["best_code"] == "016453"
    assert em_mothers["016452"]["best_limit_display"] == "50元"
    assert em_mothers["016452"]["best_row_kind"] == "qualifying"
    assert em_mothers["017641"]["best_code"] == "017641"
    assert em_mothers["017641"]["best_limit_display"] == "10元"

    # 安鑫乐渠道隔离：不应看到东财的 016453/017641
    axl_resp = client.get("/api/quadrant", params={"channel": SOURCE_CHANNEL_AXL})
    assert axl_resp.status_code == 200
    axl_body = axl_resp.json()
    assert axl_body["as_of_date"] == day_axl
    assert axl_body["summary"]["buyable_mothers"] == 0
    axl_mothers = {m["mother_code"]: m for m in axl_body["items"]}
    assert axl_mothers["016452"]["best_row_kind"] == "paused"


def test_cli_refresh_metrics_and_web_refresh_endpoint(tmp_path: Path, monkeypatch) -> None:
    fake_summary = {
        "ok": True,
        "count": 24,
        "updated_at": "2026-12-02T16:30:00+08:00",
        "source": "local_override",
        "path": str(tmp_path / "fund_metrics.json"),
        "errors": [],
    }

    monkeypatch.setattr(cli, "refresh_all_metrics", lambda data_dir: fake_summary)
    exit_code = cli.main(["--data-dir", str(tmp_path), "refresh-metrics"])
    assert exit_code == 0

    import qdii_limit.web as web_mod

    monkeypatch.setattr(web_mod, "refresh_all_metrics", lambda data_dir: fake_summary)
    client = TestClient(create_app(tmp_path))
    resp = client.post("/api/refresh-metrics")
    assert resp.status_code == 200
    assert resp.json()["count"] == 24
    assert resp.json()["source"] == "local_override"


def test_paused_eastmoney_stale_limit_never_displays_or_outranks_buyable(tmp_path: Path) -> None:
    archive = LimitArchive(tmp_path / "stale-paused")
    day = "2026-12-02"
    archive.upsert_day_channel(
        [
            _make_row(
                day=day,
                code="016055",
                channel=SOURCE_CHANNEL_EM,
                status="暂停申购",
                limit="100000000000.0",
                name="博时纳斯达克100ETF联接A",
            ),
            _make_row(
                day=day,
                code="017028",
                channel=SOURCE_CHANNEL_EM,
                status="暂停申购",
                limit="10000.0",
                name="国泰标普500ETF联接A",
                index_type="S&P 500",
            ),
            _make_row(
                day=day,
                code="017641",
                channel=SOURCE_CHANNEL_EM,
                status="限大额",
                limit="10",
                name="摩根标普500指数A",
                index_type="S&P 500",
            ),
        ],
        as_of_date=day,
        source_channel=SOURCE_CHANNEL_EM,
    )

    client = TestClient(create_app(archive.data_dir))
    day_resp = client.get(
        "/api/day",
        params={"as_of_date": day, "channel": SOURCE_CHANNEL_EM, "mode": "all"},
    )
    assert day_resp.status_code == 200
    day_items = day_resp.json()["items"]
    assert [i["fund_code"] for i in day_items] == ["017641", "016055", "017028"]
    day_by_code = {i["fund_code"]: i for i in day_items}
    assert day_by_code["016055"]["limit_display"] == "暂停申购"
    assert day_by_code["017028"]["limit_display"] == "暂停申购"
    assert day_by_code["016055"]["limit_sort_amount"] < 0
    assert day_by_code["017028"]["limit_sort_amount"] < 0
    assert day_by_code["017641"]["limit_sort_amount"] == 10.0

    q_resp = client.get("/api/quadrant", params={"channel": SOURCE_CHANNEL_EM})
    assert q_resp.status_code == 200
    q_items = q_resp.json()["items"]
    q_by_code = {i["mother_code"]: i for i in q_items}
    assert q_by_code["016055"]["best_limit_display"] == "暂停申购"
    assert q_by_code["016055"]["best_limit_unlimited"] is False
    assert q_by_code["016055"]["best_limit_sort_amount"] < 0
    assert q_by_code["017028"]["best_limit_display"] == "暂停申购"
    assert q_by_code["017028"]["best_limit_sort_amount"] < 0

    sorted_by_limit = sorted(q_items, key=lambda x: -float(x["best_limit_sort_amount"]))
    assert sorted_by_limit[0]["mother_code"] == "017641"
    assert sorted_by_limit.index(q_by_code["017641"]) < sorted_by_limit.index(q_by_code["016055"])
    assert sorted_by_limit.index(q_by_code["017641"]) < sorted_by_limit.index(q_by_code["017028"])


def test_parse_tsdata_tracking_difference_from_official_like_fixture() -> None:
    """官方字段「累计跟踪偏离度」应被解析，且与跟踪误差区分。"""
    html = """
    <table>
      <tr><th>指标</th><th>近1年</th><th>近2年</th><th>近3年</th></tr>
      <tr><td>标准差</td><td>22.17%</td><td>21.10%</td><td>20.62%</td></tr>
      <tr><td>夏普比率</td><td>-0.14</td><td>0.40</td><td>0.56</td></tr>
      <tr><td>跟踪指数</td><td>纳斯达克100指数</td><td>--</td><td>--</td></tr>
      <tr><td>跟踪误差</td><td>1.48%</td><td>1.52%</td><td>1.60%</td></tr>
      <tr><td>累计跟踪偏离度</td><td>-0.82%</td><td>-1.10%</td><td>-1.45%</td></tr>
    </table>
    """
    ts = parse_tsdata_html(html)
    assert ts["track_error"] == 1.48
    assert ts["track_diff"] == -0.82
    assert ts["track_diff_raw"] == "-0.82%"
    assert ts["track_diff_label"] == "累计跟踪偏离度"


def test_parse_tsdata_live_style_has_error_but_no_invented_diff() -> None:
    """现行东财 tsdata「指数基金指标」表仅有年化跟踪误差时，跟踪偏离必须为空。"""
    html = """
    <table class="fxtb">
      <tr>
        <th>跟踪指数</th>
        <th>年化跟踪误差</th>
        <th>同类平均跟踪误差</th>
      </tr>
      <tr>
        <td>纳斯达克100指数</td>
        <td>1.48%</td>
        <td>2.36%</td>
      </tr>
    </table>
    <p>跟踪误差：是跟踪偏离度的标准差的年化值。</p>
    """
    ts = parse_tsdata_html(html)
    assert ts["track_error"] == 1.48
    assert ts["track_diff"] is None
    assert ts["track_diff_raw"] in (None, "", "—")
    assert not ts.get("track_diff_label")


def test_missing_track_diff_stays_empty_in_share_map_and_quadrant(tmp_path: Path) -> None:
    seed = {
        "updated_at": "2026-12-02T00:00:00+08:00",
        "source": "seed",
        "funds": [
            {
                "mother_code": "016452",
                "fund_name": "南方纳斯达克100A",
                "index_type": "Nasdaq-100",
                "sibling_codes": ["016453"],
                "mgr_fee": 0.5,
                "trust_fee": 0.15,
                "sales_fee_by_code": {"016452": 0.0, "016453": 0.1},
                "sharpe_3y": 0.56,
                "sharpe_1y": -0.14,
                "std_3y": 20.62,
                "std_1y": 22.17,
                "track_error": 1.48,
                "track_error_raw": "1.48%",
                "track_diff": None,
                "scale_yi": 67.0,
                "scale_raw": "67.00亿元",
                "launch_date": "2022-11-29",
                "manager": "张三",
                "comment": "",
            }
        ],
    }
    seed_path = tmp_path / "seed.json"
    seed_path.write_text(__import__("json").dumps(seed, ensure_ascii=False), encoding="utf-8")
    share_map = build_share_metrics_map(data_dir=tmp_path, seed_path=seed_path)
    assert share_map["016452"]["track_diff"] is None
    assert share_map["016452"]["track_diff_display"] == "—"
    # 不得用跟踪误差冒充跟踪偏离
    assert share_map["016452"]["track_diff"] != share_map["016452"]["track_error"]

    archive = LimitArchive(tmp_path / "arch")
    day = "2026-12-02"
    archive.upsert_day_channel(
        [
            _make_row(
                day=day,
                code="016452",
                channel=SOURCE_CHANNEL_EM,
                status="限大额",
                limit="10",
                name="南方纳斯达克100A",
            )
        ],
        as_of_date=day,
        source_channel=SOURCE_CHANNEL_EM,
    )
    # 将自定义 seed 注入：通过覆盖 local metrics
    local = {
        "updated_at": seed["updated_at"],
        "source": "local_override",
        "funds": seed["funds"],
    }
    (archive.data_dir / "fund_metrics.json").write_text(
        __import__("json").dumps(local, ensure_ascii=False), encoding="utf-8"
    )
    client = TestClient(create_app(archive.data_dir))
    q = client.get("/api/quadrant", params={"channel": SOURCE_CHANNEL_EM})
    assert q.status_code == 200
    mother = {m["mother_code"]: m for m in q.json()["items"]}["016452"]
    assert mother["track_diff"] is None
    assert mother["track_diff_display"] == "—"


def test_quadrant_group_rank_only_compares_same_index_type(tmp_path: Path) -> None:
    """综合分排名必须在同一 index_type 内，不得跨纳指/标普比较。"""
    # 覆盖 seed 中已知母基金的质量指标，放大组内差距
    overrides = {
        "updated_at": "2026-12-02T00:00:00+08:00",
        "source": "local_override",
        "funds": [
            {
                "mother_code": "016452",
                "fund_name": "南方纳斯达克100指数发起(QDII)A",
                "index_type": "Nasdaq-100",
                "sibling_codes": ["016453"],
                "mgr_fee": 0.5,
                "trust_fee": 0.15,
                "sales_fee_by_code": {"016452": 0.0, "016453": 0.1},
                "sharpe_3y": 0.95,
                "sharpe_1y": 0.50,
                "track_error": 1.0,
                "track_diff": None,
                "scale_yi": 60.0,
            },
            {
                "mother_code": "019513",
                "fund_name": "永赢纳斯达克100指数发起(QDII)A",
                "index_type": "Nasdaq-100",
                "sibling_codes": ["019514"],
                "mgr_fee": 1.2,
                "trust_fee": 0.2,
                "sales_fee_by_code": {"019513": 0.0, "019514": 0.2},
                "sharpe_3y": 0.05,
                "sharpe_1y": -0.20,
                "track_error": 3.0,
                "track_diff": None,
                "scale_yi": 3.0,
            },
            {
                "mother_code": "017641",
                "fund_name": "摩根标普500指数(QDII)A",
                "index_type": "S&P 500",
                "sibling_codes": ["017642"],
                "mgr_fee": 0.8,
                "trust_fee": 0.2,
                "sales_fee_by_code": {"017641": 0.0, "017642": 0.2},
                "sharpe_3y": 0.40,
                "sharpe_1y": 0.0,
                "track_error": 1.5,
                "track_diff": -0.5,
                "track_diff_raw": "-0.50%",
                "track_diff_label": "累计跟踪偏离度",
                "scale_yi": 20.0,
            },
        ],
    }
    archive = LimitArchive(tmp_path / "group-rank")
    (archive.data_dir / "fund_metrics.json").write_text(
        __import__("json").dumps(overrides, ensure_ascii=False),
        encoding="utf-8",
    )
    day = "2026-12-02"
    archive.upsert_day_channel(
        [
            _make_row(
                day=day,
                code="016452",
                channel=SOURCE_CHANNEL_EM,
                status="限大额",
                limit="10",
                name="南方纳斯达克100A",
            ),
            _make_row(
                day=day,
                code="019513",
                channel=SOURCE_CHANNEL_EM,
                status="限大额",
                limit="10",
                name="永赢纳斯达克100A",
            ),
            _make_row(
                day=day,
                code="017641",
                channel=SOURCE_CHANNEL_EM,
                status="限大额",
                limit="10",
                name="摩根标普500A",
                index_type="S&P 500",
            ),
        ],
        as_of_date=day,
        source_channel=SOURCE_CHANNEL_EM,
    )
    client = TestClient(create_app(archive.data_dir))
    body = client.get("/api/quadrant", params={"channel": SOURCE_CHANNEL_EM}).json()
    assert "index_groups" in body
    group_types = [g["index_type"] for g in body["index_groups"]]
    assert "Nasdaq-100" in group_types
    assert "S&P 500" in group_types

    by_code = {m["mother_code"]: m for m in body["items"]}
    assert by_code["016452"]["index_type"] == "Nasdaq-100"
    assert by_code["019513"]["index_type"] == "Nasdaq-100"
    assert by_code["017641"]["index_type"] == "S&P 500"
    # 纳指组内：高夏普低费的 016452 应优于 019513
    assert by_code["016452"]["group_rank"] < by_code["019513"]["group_rank"]
    # 标普基金组内自有排名，不得与纳指共用一个全局序号轴去比较综合分
    nasdaq_items = [m for m in body["items"] if m["index_type"] == "Nasdaq-100"]
    sp_items = [m for m in body["items"] if m["index_type"] == "S&P 500"]
    nasdaq_ranks = sorted(m["group_rank"] for m in nasdaq_items)
    sp_ranks = sorted(m["group_rank"] for m in sp_items)
    assert nasdaq_ranks == list(range(1, len(nasdaq_items) + 1))
    assert sp_ranks == list(range(1, len(sp_items) + 1))
    assert by_code["017641"]["group_rank"] >= 1
    assert by_code["017641"]["track_diff"] == -0.5
    assert by_code["017641"]["track_diff_label"] == "累计跟踪偏离度"


def test_day_history_still_never_mix_dongcai_anxinle_totals(tmp_path: Path) -> None:
    archive = LimitArchive(tmp_path / "mix")
    day = "2026-12-02"
    archive.upsert_day_channel(
        [
            _make_row(day=day, code="016452", channel=SOURCE_CHANNEL_EM, status="限大额", limit="50", name="EM-A"),
            _make_row(day=day, code="016453", channel=SOURCE_CHANNEL_EM, status="限大额", limit="10", name="EM-C"),
        ],
        as_of_date=day,
        source_channel=SOURCE_CHANNEL_EM,
    )
    archive.upsert_day_channel(
        [
            _make_row(day=day, code="016452", channel=SOURCE_CHANNEL_AXL, status="限大额", limit="100", name="AXL-A"),
        ],
        as_of_date=day,
        source_channel=SOURCE_CHANNEL_AXL,
    )
    client = TestClient(create_app(archive.data_dir))
    em_day = client.get("/api/day", params={"as_of_date": day, "channel": SOURCE_CHANNEL_EM}).json()
    axl_day = client.get("/api/day", params={"as_of_date": day, "channel": SOURCE_CHANNEL_AXL}).json()
    assert em_day["source_channel"] == SOURCE_CHANNEL_EM
    assert axl_day["source_channel"] == SOURCE_CHANNEL_AXL
    assert all(i["source_channel"] == SOURCE_CHANNEL_EM for i in em_day["items"])
    assert all(i["source_channel"] == SOURCE_CHANNEL_AXL for i in axl_day["items"])
    # 摘要不得把两渠道相加：东财 2 行达标/开放合计应大于安鑫乐 1 行
    assert em_day["summary"]["archived_rows"] == 2
    assert axl_day["summary"]["archived_rows"] == 1
    assert (
        em_day["summary"]["open_meets_threshold"]
        + em_day["summary"]["open_below_threshold"]
        + em_day["summary"]["paused_or_closed"]
        == 2
    )
    assert (
        axl_day["summary"]["open_meets_threshold"]
        + axl_day["summary"]["open_below_threshold"]
        + axl_day["summary"]["paused_or_closed"]
        == 1
    )
    em_hist = client.get(
        "/api/history",
        params={"date_from": day, "date_to": day, "channel": SOURCE_CHANNEL_EM},
    ).json()
    axl_hist = client.get(
        "/api/history",
        params={"date_from": day, "date_to": day, "channel": SOURCE_CHANNEL_AXL},
    ).json()
    assert all(d["source_channel"] == SOURCE_CHANNEL_EM for d in em_hist["days"])
    assert all(d["source_channel"] == SOURCE_CHANNEL_AXL for d in axl_hist["days"])
    assert all(i["source_channel"] == SOURCE_CHANNEL_EM for i in em_hist["items"])
    assert all(i["source_channel"] == SOURCE_CHANNEL_AXL for i in axl_hist["items"])
    mixed = client.get("/api/day", params={"as_of_date": day, "channel": "全部"})
    assert mixed.status_code == 400


def test_parse_launch_date_strips_annotation_and_rejects_empty() -> None:
    assert parse_launch_date("2011-03-23 (15年老基)") == "2011-03-23"
    assert parse_launch_date("2022年11月29日") == "2022-11-29"
    assert parse_launch_date("—") is None
    assert parse_launch_date("") is None
    assert parse_launch_date(None) is None
    assert parse_launch_date("not-a-date") is None


def test_compute_fund_age_from_launch_date() -> None:
    age = compute_fund_age("2022-11-29", as_of_date="2026-12-02")
    assert age is not None
    assert age["launch_date"] == "2022-11-29"
    assert age["fund_age_years"] == 4.01 or abs(age["fund_age_years"] - 4.01) < 0.02
    assert "年" in age["fund_age_display"]
    assert "2022-11-29" in age["fund_age_display"]


def test_missing_launch_date_keeps_fund_age_empty() -> None:
    age = compute_fund_age("—", as_of_date="2026-12-02")
    assert age["launch_date"] is None
    assert age["fund_age_years"] is None
    assert age["fund_age_display"] == "—"


def test_seed_launch_dates_fill_fund_age_without_track_diff() -> None:
    """无本地覆盖时，seed 成立日应驱动成立年限；跟踪偏离仍全部留空。"""
    store = load_metrics_store()
    assert store["source"] == "seed"
    assert len(store["funds"]) == 24
    assert all(
        f.get("launch_date") not in (None, "", "—") for f in store["funds"]
    )
    assert all(f.get("track_diff") is None for f in store["funds"])

    share_map = build_share_metrics_map()
    mother_ages = {
        metric["mother_code"]: metric["fund_age_display"]
        for metric in share_map.values()
        if metric.get("mother_code")
    }
    assert len(mother_ages) == 24
    assert all(display not in (None, "", "—") for display in mother_ages.values())
    assert all(
        share_map[code]["track_diff"] is None for code in share_map
    )


def test_quadrant_exposes_fund_age_without_changing_composite(tmp_path: Path) -> None:
    overrides = {
        "updated_at": "2026-12-02T00:00:00+08:00",
        "source": "local_override",
        "funds": [
            {
                "mother_code": "016452",
                "fund_name": "南方纳斯达克100A",
                "index_type": "Nasdaq-100",
                "sibling_codes": ["016453"],
                "mgr_fee": 0.5,
                "trust_fee": 0.15,
                "sales_fee_by_code": {"016452": 0.0, "016453": 0.1},
                "sharpe_3y": 0.56,
                "sharpe_1y": -0.14,
                "track_error": 1.48,
                "launch_date": "2022-11-29",
                "manager": "张其思",
                "scale_yi": 67.0,
            },
            {
                "mother_code": "019513",
                "fund_name": "无成立日基金",
                "index_type": "Nasdaq-100",
                "sibling_codes": [],
                "mgr_fee": 0.5,
                "trust_fee": 0.15,
                "sales_fee_by_code": {"019513": 0.0},
                "sharpe_3y": 0.56,
                "sharpe_1y": -0.14,
                "track_error": 1.48,
                "launch_date": "—",
                "scale_yi": 10.0,
            },
        ],
    }
    archive = LimitArchive(tmp_path / "age")
    (archive.data_dir / "fund_metrics.json").write_text(
        __import__("json").dumps(overrides, ensure_ascii=False), encoding="utf-8"
    )
    day = "2026-12-02"
    archive.upsert_day_channel(
        [
            _make_row(day=day, code="016452", channel=SOURCE_CHANNEL_EM, status="限大额", limit="10", name="南方纳A"),
            _make_row(day=day, code="019513", channel=SOURCE_CHANNEL_EM, status="限大额", limit="10", name="无成立日"),
        ],
        as_of_date=day,
        source_channel=SOURCE_CHANNEL_EM,
    )
    client = TestClient(create_app(archive.data_dir))
    body = client.get("/api/quadrant", params={"channel": SOURCE_CHANNEL_EM}).json()
    by_code = {m["mother_code"]: m for m in body["items"]}
    assert by_code["016452"]["launch_date"] == "2022-11-29"
    assert by_code["016452"]["fund_age_years"] is not None
    assert by_code["016452"]["fund_age_years"] > 3
    assert "2022-11-29" in by_code["016452"]["fund_age_display"]
    assert by_code["019513"]["fund_age_years"] is None
    assert by_code["019513"]["fund_age_display"] == "—"
    # 成立年限不进入综合分：两只关键质量指标相同则综合分相同
    assert by_code["016452"]["composite_score"] == by_code["019513"]["composite_score"]


def test_resolve_quota_shared_display_verified_and_unknown() -> None:
    verified_mothers = ("096001", "017641", "016452", "019172", "019736", "539001")
    for code in verified_mothers:
        assert resolve_quota_shared_display(code) == "不共用"
    # 兄弟份额应与母基金同一结论
    assert resolve_quota_shared_display("008401") == "不共用"
    assert resolve_quota_shared_display("016453") == "不共用"
    assert resolve_quota_shared_display("021000") == "不共用"
    assert resolve_quota_shared_display("012752") == "不共用"
    # 未查过的基金不得猜测
    assert resolve_quota_shared_display("000834") == "—"
    assert resolve_quota_shared_display("019441") == "—"


def test_quadrant_exposes_quota_shared_display(tmp_path: Path) -> None:
    """四象限载荷暴露额度是否共用；已核实 6 只为不共用，未查为空/—。"""
    archive = LimitArchive(tmp_path / "quota_shared")
    day = "2026-12-02"
    archive.upsert_day_channel(
        [
            _make_row(
                day=day,
                code="016452",
                channel=SOURCE_CHANNEL_EM,
                status="限大额",
                limit="10",
                name="南方纳A",
            ),
            _make_row(
                day=day,
                code="000834",
                channel=SOURCE_CHANNEL_EM,
                status="限大额",
                limit="10",
                name="大成纳联接",
            ),
        ],
        as_of_date=day,
        source_channel=SOURCE_CHANNEL_EM,
    )
    # 空本地 metrics 覆盖：仅依赖 seed，不读写 data/fund_metrics.json
    assert not (archive.data_dir / "fund_metrics.json").exists()

    payload = build_quadrant_payload(
        archive,
        as_of_date=day,
        source_channel=SOURCE_CHANNEL_EM,
    )
    by_code = {m["mother_code"]: m for m in payload["items"]}
    verified = ("096001", "017641", "016452", "019172", "019736", "539001")
    for code in verified:
        assert by_code[code]["quota_shared_display"] == "不共用"
        share_values = {s["quota_shared_display"] for s in by_code[code]["shares"]}
        assert share_values == {"不共用"}

    assert by_code["000834"]["quota_shared_display"] == "—"
    assert by_code["019441"]["quota_shared_display"] == "—"

    client = TestClient(create_app(archive.data_dir))
    body = client.get("/api/quadrant", params={"channel": SOURCE_CHANNEL_EM}).json()
    api_by_code = {m["mother_code"]: m for m in body["items"]}
    for code in verified:
        assert api_by_code[code]["quota_shared_display"] == "不共用"
    assert api_by_code["000834"]["quota_shared_display"] == "—"
