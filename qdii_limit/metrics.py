"""被动美股 QDII 基金质量指标（费率、夏普率、波动率、跟踪误差、规模）加载与东财 F10 刷新。"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import requests
from bs4 import BeautifulSoup

from qdii_limit.timeutil import iso_shanghai, today_shanghai

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_METRICS_SEED_PATH = REPO_ROOT / "config" / "fund_metrics_seed.json"
DEFAULT_DATA_DIR = REPO_ROOT / "data"
LOCAL_METRICS_FILENAME = "fund_metrics.json"

_F10_BASE_URL = "https://fundf10.eastmoney.com"
_THREAD_LOCAL = threading.local()
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Referer": "https://fundf10.eastmoney.com/",
}


def local_metrics_path(data_dir: Path | None = None) -> Path:
    """返回本地指标覆盖路径（位于 gitignored data/ 下）。

    @param data_dir: 数据目录，默认仓库 data/
    @return: fund_metrics.json 路径
    """
    base = Path(data_dir) if data_dir else DEFAULT_DATA_DIR
    return base / LOCAL_METRICS_FILENAME


def _parse_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip().replace(",", "").replace("，", "")
    if not text or text in ("—", "--", "-", "None", "nan", "NaN"):
        return None
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def _format_pct(value: Optional[float], digits: int = 2) -> str:
    if value is None:
        return "—"
    return f"{float(value):.{digits}f}%"


def _format_num(value: Optional[float], digits: int = 2) -> str:
    if value is None:
        return "—"
    return f"{float(value):.{digits}f}"


def _format_scale(value: Optional[float]) -> str:
    if value is None:
        return "—"
    return f"{float(value):.2f}亿"


def parse_launch_date(raw: Any) -> Optional[str]:
    """从官方/种子文本中提取成立日 YYYY-MM-DD；无法识别则返回 None。

    @param raw: 原始成立日字段（可含注释）
    @return: 规范化日期或 None
    """
    if raw is None or isinstance(raw, bool):
        return None
    text = str(raw).strip()
    if not text or text in ("—", "--", "-", "None", "nan", "NaN"):
        return None
    iso_match = re.search(r"(20\d{2}|19\d{2})-(\d{2})-(\d{2})", text)
    if iso_match:
        candidate = f"{iso_match.group(1)}-{iso_match.group(2)}-{iso_match.group(3)}"
        try:
            datetime.strptime(candidate, "%Y-%m-%d")
            return candidate
        except ValueError:
            return None
    cn_match = re.search(r"(20\d{2}|19\d{2})年(\d{1,2})月(\d{1,2})日", text)
    if cn_match:
        candidate = (
            f"{cn_match.group(1)}-{int(cn_match.group(2)):02d}-{int(cn_match.group(3)):02d}"
        )
        try:
            datetime.strptime(candidate, "%Y-%m-%d")
            return candidate
        except ValueError:
            return None
    return None


def compute_fund_age(
    launch_raw: Any,
    *,
    as_of_date: Optional[str] = None,
) -> dict[str, Any]:
    """由官方成立日计算成立年限；缺日期时明确留空，不编造。

    @param launch_raw: 原始成立日
    @param as_of_date: 业务日 YYYY-MM-DD，默认上海今日
    @return: launch_date / fund_age_years / fund_age_display
    """
    launch = parse_launch_date(launch_raw)
    empty = {
        "launch_date": None,
        "fund_age_years": None,
        "fund_age_display": "—",
    }
    if not launch:
        return empty

    as_of_text = str(as_of_date or today_shanghai()).strip()
    try:
        as_of = datetime.strptime(as_of_text[:10], "%Y-%m-%d").date()
        start = datetime.strptime(launch, "%Y-%m-%d").date()
    except ValueError:
        return empty
    if as_of < start:
        return empty

    years = as_of.year - start.year
    months = as_of.month - start.month
    days = as_of.day - start.day
    if days < 0:
        months -= 1
    if months < 0:
        years -= 1
        months += 12

    day_span = (as_of - start).days
    age_years = round(day_span / 365.25, 2)
    display = f"{years}年{months}个月 · {launch}"
    return {
        "launch_date": launch,
        "fund_age_years": age_years,
        "fund_age_display": display,
    }


def _normalize_mother_record(raw: dict[str, Any]) -> dict[str, Any]:
    mother_code = str(raw.get("mother_code") or raw.get("code") or "").strip().zfill(6)
    siblings = [
        str(c).strip().zfill(6)
        for c in (raw.get("sibling_codes") or [])
        if str(c).strip()
    ]
    sales_raw = raw.get("sales_fee_by_code") or {}
    sales_fee_by_code: dict[str, float] = {}
    for code, fee in sales_raw.items():
        parsed = _parse_float(fee)
        if parsed is not None:
            sales_fee_by_code[str(code).strip().zfill(6)] = round(parsed, 4)
    if mother_code and mother_code not in sales_fee_by_code:
        sales_fee_by_code[mother_code] = 0.0

    mgr_fee = _parse_float(raw.get("mgr_fee"))
    trust_fee = _parse_float(raw.get("trust_fee"))
    sharpe_3y = _parse_float(raw.get("sharpe_3y"))
    sharpe_1y = _parse_float(raw.get("sharpe_1y"))
    std_3y = _parse_float(raw.get("std_3y"))
    std_1y = _parse_float(raw.get("std_1y"))
    track_error = _parse_float(raw.get("track_error"))
    track_diff = _parse_float(raw.get("track_diff"))
    scale_yi = _parse_float(raw.get("scale_yi"))

    track_error_raw = str(raw.get("track_error_raw") or "").strip()
    if not track_error_raw:
        track_error_raw = _format_pct(track_error)

    track_diff_raw = str(raw.get("track_diff_raw") or "").strip()
    if not track_diff_raw:
        track_diff_raw = _format_pct(track_diff) if track_diff is not None else "—"
    track_diff_label = str(raw.get("track_diff_label") or "").strip()
    if track_diff is None:
        track_diff_raw = "—"
        track_diff_label = ""

    scale_raw = str(raw.get("scale_raw") or "").strip()
    if not scale_raw:
        scale_raw = f"{scale_yi:.2f}亿元" if scale_yi is not None else "—"

    return {
        "mother_code": mother_code,
        "fund_name": str(raw.get("fund_name") or ""),
        "index_type": str(raw.get("index_type") or ""),
        "sibling_codes": siblings,
        "mgr_fee": mgr_fee,
        "trust_fee": trust_fee,
        "sales_fee_by_code": sales_fee_by_code,
        "sharpe_3y": sharpe_3y,
        "sharpe_1y": sharpe_1y,
        "std_3y": std_3y,
        "std_1y": std_1y,
        "track_error": track_error,
        "track_error_raw": track_error_raw,
        "track_diff": track_diff,
        "track_diff_raw": track_diff_raw,
        "track_diff_label": track_diff_label,
        "scale_yi": scale_yi,
        "scale_raw": scale_raw,
        "launch_date": parse_launch_date(raw.get("launch_date")) or "—",
        "manager": str(raw.get("manager") or "—"),
        "comment": str(raw.get("comment") or ""),
    }


def _read_json_file(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"metrics file must be a JSON object: {path}")
    return data


def load_metrics_store(
    data_dir: Path | None = None,
    seed_path: Path | None = None,
) -> dict[str, Any]:
    """加载母基金质量指标（seed 为底座，本地 fund_metrics.json 按 mother_code 合并覆盖）。

    @param data_dir: 归档目录，默认仓库 data/
    @param seed_path: 种子文件路径，默认 config/fund_metrics_seed.json
    @return: {"updated_at": str, "source": "seed"|"local_override", "funds": list[dict]}
    """
    resolved_seed = Path(seed_path) if seed_path else DEFAULT_METRICS_SEED_PATH
    seed_data = _read_json_file(resolved_seed) if resolved_seed.exists() else {"funds": []}

    merged_by_code: dict[str, dict[str, Any]] = {}
    ordered_codes: list[str] = []
    for item in seed_data.get("funds") or []:
        norm = _normalize_mother_record(item)
        code = norm["mother_code"]
        if not code:
            continue
        merged_by_code[code] = norm
        ordered_codes.append(code)

    updated_at = str(seed_data.get("updated_at") or "")
    source = "seed"

    local_path = local_metrics_path(data_dir)
    if local_path.exists():
        local_data = _read_json_file(local_path)
        for item in local_data.get("funds") or []:
            norm = _normalize_mother_record(item)
            code = norm["mother_code"]
            if not code:
                continue
            if code in merged_by_code:
                base = dict(merged_by_code[code])
                # 合并销售服务费字典与非空属性
                merged_sales = dict(base.get("sales_fee_by_code") or {})
                merged_sales.update(norm.get("sales_fee_by_code") or {})
                base.update(norm)
                base["sales_fee_by_code"] = merged_sales
                merged_by_code[code] = base
            else:
                merged_by_code[code] = norm
                ordered_codes.append(code)
        updated_at = str(local_data.get("updated_at") or updated_at)
        source = "local_override"

    return {
        "updated_at": updated_at,
        "source": source,
        "funds": [merged_by_code[c] for c in ordered_codes if c in merged_by_code],
    }


def compute_composite_score(
    mgr_fee: Optional[float],
    total_fee: Optional[float],
    sharpe_3y: Optional[float],
    sharpe_1y: Optional[float],
    track_error: Optional[float],
) -> Optional[float]:
    """计算 0~100 综合性价比参考分（越低费 + 越高夏普 + 越低误差得分越高）。

    权重：综合费率 35% + 夏普比率 45% + 跟踪误差 20%。

    @param mgr_fee: 管理费(%)
    @param total_fee: 综合费率(%)（管理费+托管费）
    @param sharpe_3y: 近3年夏普
    @param sharpe_1y: 近1年夏普
    @param track_error: 跟踪误差(%)
    @return: 0~100 分数或 None
    """
    if total_fee is None and mgr_fee is None:
        return None
    fee_val = total_fee if total_fee is not None else float(mgr_fee or 0.0)
    mgr_val = mgr_fee if mgr_fee is not None else fee_val
    fee_score = max(0.0, min(35.0, (1.80 - fee_val) / 1.30 * 35.0))
    if sharpe_3y is not None:
        sharpe_ref = sharpe_3y
    elif sharpe_1y is not None:
        sharpe_ref = sharpe_1y * 0.7
    else:
        sharpe_ref = 0.0
    sharpe_score = max(0.0, min(45.0, (sharpe_ref + 0.20) / 1.10 * 45.0))
    if track_error is not None:
        err_score = max(0.0, min(20.0, (3.20 - track_error) / 2.40 * 20.0))
    else:
        err_score = 10.0 if mgr_val <= 0.85 else 6.0
    return round(fee_score + sharpe_score + err_score, 1)


def build_share_metrics_map(
    data_dir: Path | None = None,
    *,
    seed_path: Path | None = None,
    as_of_date: Optional[str] = None,
) -> dict[str, dict[str, Any]]:
    """将母基金质量指标展开为 fund_code -> metrics_dict（覆盖全部份额代码）。

    @param data_dir: 归档目录
    @param seed_path: 种子文件路径
    @param as_of_date: 计算成立年限的业务日，默认上海今日
    @return: 57 码（及任何额外配置）映射
    """
    store = load_metrics_store(data_dir=data_dir, seed_path=seed_path)
    result: dict[str, dict[str, Any]] = {}
    for mother in store["funds"]:
        mother_code = mother["mother_code"]
        mgr_fee = mother.get("mgr_fee")
        trust_fee = mother.get("trust_fee")
        base_total_fee = (
            round(mgr_fee + trust_fee, 4)
            if mgr_fee is not None and trust_fee is not None
            else None
        )
        sharpe_3y = mother.get("sharpe_3y")
        sharpe_1y = mother.get("sharpe_1y")
        std_3y = mother.get("std_3y")
        std_1y = mother.get("std_1y")
        track_error = mother.get("track_error")
        track_diff = mother.get("track_diff")
        track_diff_label = str(mother.get("track_diff_label") or "").strip()
        scale_yi = mother.get("scale_yi")
        age = compute_fund_age(mother.get("launch_date"), as_of_date=as_of_date)
        composite_score = compute_composite_score(
            mgr_fee, base_total_fee, sharpe_3y, sharpe_1y, track_error
        )

        sales_map: dict[str, float] = mother.get("sales_fee_by_code") or {}
        all_codes = [mother_code] + [c for c in mother.get("sibling_codes") or [] if c != mother_code]
        for code in all_codes:
            sales_fee = sales_map.get(code)
            if sales_fee is None and code == mother_code:
                sales_fee = 0.0
            total_fee = (
                round(base_total_fee + (sales_fee or 0.0), 4)
                if base_total_fee is not None
                else None
            )
            result[code] = {
                "mother_code": mother_code,
                "mgr_fee": mgr_fee,
                "trust_fee": trust_fee,
                "sales_fee": sales_fee,
                "base_total_fee": base_total_fee,
                "total_fee": total_fee,
                "sharpe_3y": sharpe_3y,
                "sharpe_1y": sharpe_1y,
                "std_3y": std_3y,
                "std_1y": std_1y,
                "track_error": track_error,
                "track_error_raw": mother.get("track_error_raw") or _format_pct(track_error),
                "track_diff": track_diff,
                "track_diff_raw": mother.get("track_diff_raw") or (
                    _format_pct(track_diff) if track_diff is not None else "—"
                ),
                "track_diff_label": track_diff_label if track_diff is not None else "",
                "scale_yi": scale_yi,
                "scale_raw": mother.get("scale_raw") or _format_scale(scale_yi),
                "composite_score": composite_score,
                "launch_date": age["launch_date"] or "—",
                "fund_age_years": age["fund_age_years"],
                "fund_age_display": age["fund_age_display"],
                "manager": mother.get("manager") or "—",
                "comment": mother.get("comment") or "",
                "mgr_fee_display": _format_pct(mgr_fee),
                "trust_fee_display": _format_pct(trust_fee),
                "sales_fee_display": _format_pct(sales_fee),
                "base_total_fee_display": _format_pct(base_total_fee),
                "total_fee_display": _format_pct(total_fee),
                "sharpe_3y_display": _format_num(sharpe_3y),
                "sharpe_1y_display": _format_num(sharpe_1y),
                "track_error_display": _format_pct(track_error),
                "track_diff_display": (
                    _format_pct(track_diff) if track_diff is not None else "—"
                ),
                "scale_display": _format_scale(scale_yi),
            }
    return result


def empty_share_metrics() -> dict[str, Any]:
    """未命中质量指标记录时的安全默认值。"""
    return {
        "mother_code": None,
        "mgr_fee": None,
        "trust_fee": None,
        "sales_fee": None,
        "base_total_fee": None,
        "total_fee": None,
        "sharpe_3y": None,
        "sharpe_1y": None,
        "std_3y": None,
        "std_1y": None,
        "track_error": None,
        "track_error_raw": "—",
        "track_diff": None,
        "track_diff_raw": "—",
        "track_diff_label": "",
        "scale_yi": None,
        "scale_raw": "—",
        "composite_score": None,
        "launch_date": "—",
        "fund_age_years": None,
        "fund_age_display": "—",
        "manager": "—",
        "comment": "",
        "mgr_fee_display": "—",
        "trust_fee_display": "—",
        "sales_fee_display": "—",
        "base_total_fee_display": "—",
        "total_fee_display": "—",
        "sharpe_3y_display": "—",
        "sharpe_1y_display": "—",
        "track_error_display": "—",
        "track_diff_display": "—",
        "scale_display": "—",
    }


def parse_jjfl_html(html: str) -> dict[str, Optional[float]]:
    """解析东财 F10 费率页 (`jjfl_{code}.html`)。

    @param html: 页面 HTML 文本
    @return: {"mgr_fee": float|None, "trust_fee": float|None, "sales_fee": float|None}
    """
    text = BeautifulSoup(html or "", "html.parser").get_text(" ", strip=True)
    mgr_match = re.search(r"管理费率[^0-9]*?(\d+(?:\.\d+)?)\s*%", text)
    trust_match = re.search(r"托管费率[^0-9]*?(\d+(?:\.\d+)?)\s*%", text)
    sales_match = re.search(r"销售服务费率[^0-9]*?(\d+(?:\.\d+)?)\s*%", text)
    sales_fee: Optional[float] = None
    if sales_match:
        sales_fee = float(sales_match.group(1))
    elif "销售服务费" in text and "0.00%" in text:
        sales_fee = 0.0
    elif re.search(r"销售服务费率\s*[:：]?\s*(?:--|—|免费|不收取)", text):
        sales_fee = 0.0
    return {
        "mgr_fee": float(mgr_match.group(1)) if mgr_match else None,
        "trust_fee": float(trust_match.group(1)) if trust_match else None,
        "sales_fee": sales_fee,
    }


_TRACK_DIFF_LABEL_PRIORITY = (
    "累计跟踪偏离度",
    "日均跟踪偏离度",
    "年化跟踪偏离度",
    "跟踪偏离度",
)


def _match_track_diff_label(head: str) -> Optional[str]:
    """识别官方跟踪偏离字段名；不含跟踪误差。

    @param head: 表格首列文本
    @return: 规范化标签，未识别则 None
    """
    text = str(head or "").strip()
    if not text or "误差" in text:
        return None
    for label in _TRACK_DIFF_LABEL_PRIORITY:
        if label in text:
            return label
    return None


def parse_tsdata_html(html: str) -> dict[str, Any]:
    """解析东财 F10 特色数据页 (`tsdata_{code}.html`)。

    跟踪误差与跟踪偏离分列：仅当页面出现官方「跟踪偏离度」类字段时才写入数值，
    绝不把年化跟踪误差或说明文案里的「偏离」词义推算成偏离值。

    @param html: 页面 HTML 文本
    @return: 夏普/波动/跟踪误差/跟踪偏离等字段
    """
    soup = BeautifulSoup(html or "", "html.parser")
    out: dict[str, Any] = {
        "std_1y": None,
        "std_3y": None,
        "sharpe_1y": None,
        "sharpe_3y": None,
        "track_error": None,
        "track_error_raw": None,
        "track_diff": None,
        "track_diff_raw": None,
        "track_diff_label": None,
    }
    pending_annual_te_col = False
    for tr in soup.find_all("tr"):
        cells = [c.get_text(strip=True) for c in tr.find_all(["th", "td"])]
        if not cells:
            continue
        head = cells[0]
        if head == "标准差" and len(cells) >= 4:
            out["std_1y"] = _parse_float(cells[1])
            out["std_3y"] = _parse_float(cells[3])
            continue
        if head == "夏普比率" and len(cells) >= 4:
            out["sharpe_1y"] = _parse_float(cells[1])
            out["sharpe_3y"] = _parse_float(cells[3])
            continue

        diff_label = _match_track_diff_label(head)
        if diff_label and len(cells) >= 2 and out["track_diff"] is None:
            for cell in cells[1:]:
                if "%" in cell or _parse_float(cell) is not None:
                    val = _parse_float(cell)
                    if val is not None:
                        out["track_diff"] = val
                        out["track_diff_raw"] = cell if "%" in cell else _format_pct(val)
                        out["track_diff_label"] = diff_label
                        break
            continue

        # 现行东财「指数基金指标」表头：跟踪指数 | 年化跟踪误差 | 同类平均跟踪误差
        if head == "跟踪指数" and any("年化跟踪误差" in c for c in cells):
            pending_annual_te_col = True
            continue
        if pending_annual_te_col and out["track_error"] is None and len(cells) >= 2:
            pending_annual_te_col = False
            for cell in cells[1:]:
                if "%" in cell:
                    val = _parse_float(cell)
                    if val is not None:
                        out["track_error"] = val
                        out["track_error_raw"] = cell
                        break
            continue

        if head in ("跟踪误差", "年化跟踪误差") and len(cells) >= 2:
            for cell in cells[1:]:
                if "%" in cell:
                    val = _parse_float(cell)
                    if val is not None:
                        out["track_error"] = val
                        out["track_error_raw"] = cell
                        break
            continue

        if (
            out["track_error"] is None
            and len(cells) >= 2
            and head not in ("跟踪指数",)
            and "偏离" not in head
            and any(k in head for k in ("标普", "纳斯达克", "指数", "跟踪"))
        ):
            for cell in cells[1:]:
                if "%" in cell:
                    val = _parse_float(cell)
                    if val is not None:
                        out["track_error"] = val
                        out["track_error_raw"] = cell
                        break
    return out


def parse_jbgk_html(html: str) -> dict[str, Any]:
    """解析东财 F10 基本概况页 (`jbgk_{code}.html`)。

    @param html: 页面 HTML 文本
    @return: {"launch_date", "scale_yi", "scale_raw", "manager"}
    """
    soup = BeautifulSoup(html or "", "html.parser")
    kv: dict[str, str] = {}
    for tr in soup.find_all("tr"):
        ths = tr.find_all("th")
        tds = tr.find_all("td")
        for h, d in zip(ths, tds):
            kv[h.get_text(strip=True)] = d.get_text(strip=True)

    est_str = kv.get("成立日期/规模", "")
    launch_date = None
    m_est = re.search(r"(\d{4})年(\d{2})月(\d{2})日", est_str)
    if m_est:
        launch_date = f"{m_est.group(1)}-{m_est.group(2)}-{m_est.group(3)}"

    scale_str = kv.get("资产规模", "") or est_str
    scale_yi: Optional[float] = None
    scale_raw: Optional[str] = None
    m_scale = re.search(r"([\d,.]+)\s*(亿元|万元|亿|万)", scale_str)
    if m_scale:
        num = _parse_float(m_scale.group(1))
        unit = m_scale.group(2)
        if num is not None:
            if "万" in unit:
                scale_yi = round(num / 10000.0, 2)
                scale_raw = f"{scale_yi:.2f}亿元"
            else:
                scale_yi = round(num, 2)
                scale_raw = f"{scale_yi:.2f}亿元"

    mgr_str = kv.get("基金经理", "").strip()
    manager = mgr_str.split("、")[0].strip() if mgr_str else None
    return {
        "launch_date": launch_date,
        "scale_yi": scale_yi,
        "scale_raw": scale_raw,
        "manager": manager,
    }


def _get_session() -> requests.Session:
    session = getattr(_THREAD_LOCAL, "session", None)
    if session is None:
        session = requests.Session()
        # 禁用系统代理环境变量，防止 macOS 本地代理截胡东财请求
        session.trust_env = False
        session.headers.update(_HEADERS)
        _THREAD_LOCAL.session = session
    return session


def _default_http_get(url: str) -> str:
    session = _get_session()
    last_exc: Exception | None = None
    for _ in range(2):
        try:
            resp = session.get(url, timeout=8)
            resp.raise_for_status()
            if not resp.encoding or resp.encoding.lower() == "iso-8859-1":
                resp.encoding = resp.apparent_encoding or "utf-8"
            return resp.text
        except requests.RequestException as exc:
            last_exc = exc
    assert last_exc is not None
    raise last_exc


def fetch_single_mother_metrics(
    mother_item: dict[str, Any],
    *,
    http_get: Callable[[str], str] | None = None,
    errors_out: Optional[List[str]] = None,
) -> dict[str, Any]:
    """在线抓取单只母基金及其关联份额的 F10 指标，单项失败保留原值。

    @param mother_item: 原母基金字典
    @param http_get: 可注入的抓取函数 (url) -> html
    @param errors_out: 可选错误收集列表
    @return: 更新后的母基金字典
    """
    fetcher = http_get or _default_http_get
    updated = _normalize_mother_record(mother_item)
    code = updated["mother_code"]
    sales_map = dict(updated.get("sales_fee_by_code") or {})

    # 1. 母基金费率 jjfl
    try:
        jjfl_data = parse_jjfl_html(fetcher(f"{_F10_BASE_URL}/jjfl_{code}.html"))
        if jjfl_data["mgr_fee"] is not None:
            updated["mgr_fee"] = jjfl_data["mgr_fee"]
        if jjfl_data["trust_fee"] is not None:
            updated["trust_fee"] = jjfl_data["trust_fee"]
        if jjfl_data["sales_fee"] is not None:
            sales_map[code] = round(jjfl_data["sales_fee"], 4)
    except Exception as exc:  # noqa: BLE001
        if errors_out is not None:
            errors_out.append(f"{code} jjfl: {exc}")

    # 2. 关联份额销售服务费 jjfl
    for sib in updated.get("sibling_codes") or []:
        try:
            sib_data = parse_jjfl_html(fetcher(f"{_F10_BASE_URL}/jjfl_{sib}.html"))
            if sib_data["sales_fee"] is not None:
                sales_map[sib] = round(sib_data["sales_fee"], 4)
        except Exception as exc:  # noqa: BLE001
            if errors_out is not None:
                errors_out.append(f"{sib} jjfl: {exc}")
    updated["sales_fee_by_code"] = sales_map

    # 3. 特色数据 tsdata（夏普、标准差、跟踪误差、跟踪偏离）
    try:
        ts_data = parse_tsdata_html(fetcher(f"{_F10_BASE_URL}/tsdata_{code}.html"))
        for key in (
            "std_1y",
            "std_3y",
            "sharpe_1y",
            "sharpe_3y",
            "track_error",
            "track_error_raw",
            "track_diff",
            "track_diff_raw",
            "track_diff_label",
        ):
            if ts_data.get(key) is not None:
                updated[key] = ts_data[key]
    except Exception as exc:  # noqa: BLE001
        if errors_out is not None:
            errors_out.append(f"{code} tsdata: {exc}")

    # 4. 基本概况 jbgk（成立日、规模、基金经理）
    try:
        gk_data = parse_jbgk_html(fetcher(f"{_F10_BASE_URL}/jbgk_{code}.html"))
        if gk_data.get("launch_date"):
            updated["launch_date"] = gk_data["launch_date"]
        if gk_data.get("scale_yi") is not None:
            updated["scale_yi"] = gk_data["scale_yi"]
            updated["scale_raw"] = gk_data["scale_raw"]
        if gk_data.get("manager"):
            updated["manager"] = gk_data["manager"]
    except Exception as exc:  # noqa: BLE001
        if errors_out is not None:
            errors_out.append(f"{code} jbgk: {exc}")

    return updated


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=".metrics_", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def refresh_all_metrics(
    data_dir: Path | None = None,
    *,
    http_get: Callable[[str], str] | None = None,
    max_workers: int = 4,
    seed_path: Path | None = None,
) -> dict[str, Any]:
    """并发刷新全部被动母基金的 F10 指标，原子落盘至 data_dir/fund_metrics.json。

    @param data_dir: 归档目录，默认仓库 data/
    @param http_get: 可选测试注入函数
    @param max_workers: 并发线程数，默认 4
    @param seed_path: 可选种子路径
    @return: 刷新结果摘要
    """
    store = load_metrics_store(data_dir=data_dir, seed_path=seed_path)
    base_funds = list(store["funds"])
    errors: list[str] = []
    errors_lock = threading.Lock()
    results_by_idx: dict[int, dict[str, Any]] = {}

    def _worker(idx: int, item: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        local_errs: list[str] = []
        refreshed = fetch_single_mother_metrics(
            item, http_get=http_get, errors_out=local_errs
        )
        if local_errs:
            with errors_lock:
                errors.extend(local_errs)
        return idx, refreshed

    worker_count = max(1, min(int(max_workers), len(base_funds) or 1))
    with ThreadPoolExecutor(max_workers=worker_count) as pool:
        futures = [
            pool.submit(_worker, idx, item)
            for idx, item in enumerate(base_funds)
        ]
        for fut in as_completed(futures):
            idx, refreshed = fut.result()
            results_by_idx[idx] = refreshed

    ordered_funds = [results_by_idx[i] for i in range(len(base_funds))]
    updated_at = iso_shanghai()
    target = local_metrics_path(data_dir)
    payload = {
        "updated_at": updated_at,
        "source": "local_override",
        "funds": ordered_funds,
    }
    _write_json_atomic(target, payload)
    return {
        "ok": True,
        "count": len(ordered_funds),
        "updated_at": updated_at,
        "source": "local_override",
        "path": str(target),
        "errors": errors,
    }
