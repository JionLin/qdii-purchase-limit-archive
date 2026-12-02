"""本地 FastAPI 可视化页：场外申购限额归档（127.0.0.1:18766）。

@author jiaolin
"""

from __future__ import annotations

import logging
import tempfile
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from qdii_limit.constants import SOURCE_CHANNEL_EM
from qdii_limit.fetch_em import fetch_today_if_missing, snapshot_watchlist
from qdii_limit.import_anxinle import import_anxinle_csv
from qdii_limit.metrics import load_metrics_store, refresh_all_metrics
from qdii_limit.store import LimitArchive
from qdii_limit.timeutil import today_shanghai
from qdii_limit.watchlist import (
    resolve_watchlist_path,
    save_local_watchlist_codes,
    threshold_yuan,
    watchlist_codes,
    watchlist_meta,
    watchlist_source,
)
from qdii_limit.web_service import (
    MODE_ALL,
    MODE_THRESHOLD,
    archive_date_range,
    build_day_payload,
    build_history_payload,
    build_quadrant_payload,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
LOGGER = logging.getLogger("qdii_limit.web")

REPO_ROOT = Path(__file__).resolve().parents[1]
STATIC_DIR = REPO_ROOT / "static"


class WatchlistPayload(BaseModel):
    """监视清单代码请求体。"""

    codes: list[str] = Field(default_factory=list)


class FetchPayload(BaseModel):
    """抓取今日东财请求体。"""

    as_of_date: Optional[str] = None


def _initial_startup_fetch_state() -> dict[str, object]:
    return {
        "status": "idle",
        "as_of_date": None,
        "rows_written": 0,
        "error": None,
    }


def start_startup_fetch_em(
    archive: LimitArchive,
    state: Optional[dict[str, object]] = None,
) -> None:
    """后台线程执行启动抓取：当天无东财归档才抓取，失败只记日志并记录状态。

    @param archive: 归档对象
    @param state: 可选共享状态字典（供 /api/meta 透出给前端）
    @return: 无
    """
    status_store = state if state is not None else _initial_startup_fetch_state()
    status_store.update({"status": "running", "error": None})

    def run_startup_fetch() -> None:
        try:
            result = fetch_today_if_missing(archive)
        except Exception as exc:  # noqa: BLE001 - 启动抓取失败不影响页面服务
            LOGGER.exception("startup fetch-em failed")
            status_store.update({"status": "error", "error": str(exc)})
            return
        if result is None:
            LOGGER.info("startup fetch-em skipped: today already archived")
            status_store.update(
                {"status": "skipped", "as_of_date": today_shanghai(), "rows_written": 0}
            )
            return
        written, day = result
        LOGGER.info("startup fetch-em wrote %s rows for %s", written, day)
        status_store.update({"status": "done", "as_of_date": day, "rows_written": int(written)})

    threading.Thread(target=run_startup_fetch, name="startup-fetch-em", daemon=True).start()


def _build_watchlist_response(archive: LimitArchive, *, include_note: bool) -> dict:
    codes = watchlist_codes(data_dir=archive.data_dir)
    meta = watchlist_meta(data_dir=archive.data_dir)
    funds = [
        {
            "fund_code": code,
            "fund_name": str(meta.get(code, {}).get("fund_name") or ""),
            "index_type": str(meta.get(code, {}).get("index_type") or ""),
        }
        for code in codes
    ]
    payload: dict[str, object] = {
        "codes": codes,
        "funds": funds,
        "count": len(codes),
        "source": watchlist_source(archive.data_dir),
        "path": str(resolve_watchlist_path(archive.data_dir)),
    }
    if include_note:
        payload["note"] = (
            "编辑保存写入 data/watchlist.local.yaml（gitignore），"
            "不会改动已提交的 config/watchlist.yaml；删除本地覆盖即回退默认清单。"
        )
    return payload


def create_app(data_dir: Path | None = None) -> FastAPI:
    """创建 FastAPI 应用。

    @param data_dir: 归档目录，默认仓库 data/
    @return: FastAPI 实例
    """
    archive = LimitArchive(data_dir)
    startup_fetch_state = _initial_startup_fetch_state()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        start_startup_fetch_em(archive, state=startup_fetch_state)
        yield

    app = FastAPI(title="QDII OTC Purchase Limit Archive", version="0.1.0", lifespan=lifespan)

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/api/health")
    def health() -> dict[str, str]:
        """服务健康检查。

        @return: 健康状态
        """
        return {
            "status": "ok",
            "service": "qdii-otc-limit-archive",
            "bind_hint": "127.0.0.1:18766",
        }

    @app.get("/api/day")
    def api_day(
        as_of_date: Optional[str] = Query(default=None),
        channel: str = Query(default=SOURCE_CHANNEL_EM, alias="channel"),
        mode: str = Query(default=MODE_THRESHOLD),
        q: str = Query(default=""),
    ) -> dict:
        """单日摘要 + 表格（强制单一渠道）。

        @param as_of_date: 业务日，默认上海今日
        @param channel: 东财|安鑫乐
        @param mode: threshold|all
        @param q: 搜索
        @return: 日视图载荷
        """
        try:
            return build_day_payload(
                archive,
                as_of_date=as_of_date,
                source_channel=channel,
                mode=mode,
                query=q,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/history")
    def api_history(
        date_from: str = Query(...),
        date_to: str = Query(...),
        channel: str = Query(..., description="必填：东财或安鑫乐"),
        mode: str = Query(default=MODE_THRESHOLD),
        q: str = Query(default=""),
    ) -> dict:
        """历史日期范围（必填渠道，禁止混用）。

        返回每日摘要 days，以及基金×日期明细 items。

        @param date_from: 起始日
        @param date_to: 结束日
        @param channel: 渠道
        @param mode: threshold|all
        @param q: 搜索
        @return: 历史载荷
        """
        try:
            return build_history_payload(
                archive,
                date_from=date_from,
                date_to=date_to,
                source_channel=channel,
                mode=mode,
                query=q,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/fetch-em")
    def api_fetch_em(payload: FetchPayload | None = None) -> dict:
        """抓取今日东财（source_channel 恒为东财）。漏抓交易日无法回补。

        @param payload: 可选业务日
        @return: 抓取结果
        """
        body = payload or FetchPayload()
        try:
            count, day = snapshot_watchlist(
                as_of_date=body.as_of_date,
                archive=archive,
            )
        except Exception as exc:  # noqa: BLE001 - 页面需展示错误
            LOGGER.exception("fetch-em failed")
            raise HTTPException(status_code=500, detail=f"抓取失败：{exc}") from exc

        day_view = build_day_payload(
            archive,
            as_of_date=day,
            source_channel=SOURCE_CHANNEL_EM,
            mode=MODE_THRESHOLD,
        )
        return {
            "ok": True,
            "source_channel": SOURCE_CHANNEL_EM,
            "as_of_date": day,
            "rows_written": int(count),
            "note": "漏抓的东财交易日无法事后回补；同日同渠道重跑仅覆盖该日该渠道。",
            "summary": day_view["summary"],
        }

    @app.post("/api/import-anxinle")
    async def api_import_anxinle(
        file: UploadFile = File(...),
        only_watchlist: bool = Query(default=True),
    ) -> dict:
        """上传并导入安鑫乐 CSV（导入行渠道恒为安鑫乐）。

        @param file: CSV 文件
        @param only_watchlist: 是否仅监视清单
        @return: 导入统计
        """
        suffix = Path(file.filename or "upload.csv").suffix or ".csv"
        raw = await file.read()
        if not raw:
            raise HTTPException(status_code=400, detail="empty upload")
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
            tmp.write(raw)
            tmp_path = Path(tmp.name)
        try:
            stats = import_anxinle_csv(
                tmp_path,
                archive=archive,
                only_watchlist=only_watchlist,
                source_url=f"web-upload:{file.filename or 'upload.csv'}",
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.exception("import-anxinle failed")
            raise HTTPException(status_code=400, detail=f"导入失败：{exc}") from exc
        finally:
            tmp_path.unlink(missing_ok=True)

        return {
            "ok": True,
            "source_channel": "安鑫乐",
            **stats,
        }

    @app.get("/api/watchlist")
    def get_watchlist() -> dict:
        """读取当前生效监视清单（本地覆盖优先）。

        @return: codes / funds 与来源说明
        """
        return _build_watchlist_response(archive, include_note=True)

    @app.put("/api/watchlist")
    def put_watchlist(payload: WatchlistPayload) -> dict:
        """保存本地监视清单覆盖。

        @param payload: codes
        @return: 保存后的清单信息
        """
        save_local_watchlist_codes(payload.codes, data_dir=archive.data_dir)
        return _build_watchlist_response(archive, include_note=False)

    @app.get("/api/quadrant")
    def api_quadrant(
        as_of_date: Optional[str] = Query(default=None),
        channel: str = Query(default=SOURCE_CHANNEL_EM),
    ) -> dict:
        """24 只被动美股指数母基金四象限选基数据（强制单一渠道）。

        @param as_of_date: 可选业务日，默认取该渠道最新归档日
        @param channel: 东财|安鑫乐
        @return: 四象限载荷
        """
        try:
            return build_quadrant_payload(
                archive,
                as_of_date=as_of_date,
                source_channel=channel,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/refresh-metrics")
    def api_refresh_metrics() -> dict:
        """在线刷新 24 只母基金的东财 F10 费率/夏普/跟踪误差指标。

        @return: 刷新结果摘要
        """
        try:
            return refresh_all_metrics(archive.data_dir)
        except Exception as exc:  # noqa: BLE001
            LOGGER.exception("refresh-metrics failed")
            raise HTTPException(status_code=500, detail=f"刷新指标失败：{exc}") from exc

    @app.get("/")
    def index() -> FileResponse:
        """本地中文页面入口。

        @return: index.html
        """
        index_path = STATIC_DIR / "index.html"
        if not index_path.exists():
            raise HTTPException(status_code=500, detail="static/index.html missing")
        return FileResponse(index_path, media_type="text/html; charset=utf-8")

    @app.get("/api/meta")
    def api_meta() -> dict:
        """页面元信息。

        @return: 今日与默认渠道等
        """
        metrics_store = load_metrics_store(data_dir=archive.data_dir)
        return {
            "today": today_shanghai(),
            "default_channel": SOURCE_CHANNEL_EM,
            "channels": ["东财", "安鑫乐"],
            "modes": [MODE_THRESHOLD, MODE_ALL],
            "timezone": "Asia/Shanghai",
            "threshold_yuan": threshold_yuan(),
            "startup_fetch": dict(startup_fetch_state),
            "metrics_source": metrics_store["source"],
            "metrics_updated_at": metrics_store["updated_at"],
            "metrics_count": len(metrics_store["funds"]),
            "archive_ranges": {
                "东财": archive_date_range(archive, source_channel="东财"),
                "安鑫乐": archive_date_range(archive, source_channel="安鑫乐"),
            },
        }

    # 便于测试注入
    app.state.archive = archive
    app.state.startup_fetch_state = startup_fetch_state
    return app


app = create_app()
