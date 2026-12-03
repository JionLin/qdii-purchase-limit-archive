from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from qdii_limit import cli
from qdii_limit.constants import SOURCE_CHANNEL_AXL, SOURCE_CHANNEL_EM
from qdii_limit.metrics import (
    build_share_metrics_map,
    load_metrics_store,
    parse_jbgk_html,
    parse_jjfl_html,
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


def test_refresh_all_metrics_writes_local_override_atomically(tmp_path: Path) -> None:
    def mock_http_get(url: str) -> str:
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
