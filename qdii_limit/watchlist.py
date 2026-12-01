"""监视清单加载；支持 data/ 下本地覆盖文件优先。"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Set

import yaml

from qdii_limit.constants import DEFAULT_THRESHOLD_YUAN

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_WATCHLIST_PATH = REPO_ROOT / "config" / "watchlist.yaml"
DEFAULT_DATA_DIR = REPO_ROOT / "data"
LOCAL_WATCHLIST_NAME = "watchlist.local.yaml"


def local_watchlist_path(data_dir: Path | None = None) -> Path:
    """返回 gitignored 本地覆盖路径。

    @param data_dir: 归档目录，默认仓库 data/
    @return: 本地 YAML 路径
    """
    base = Path(data_dir) if data_dir else DEFAULT_DATA_DIR
    return base / LOCAL_WATCHLIST_NAME


def resolve_watchlist_path(data_dir: Path | None = None) -> Path:
    """解析实际使用的监视清单路径（本地覆盖优先）。

    @param data_dir: 归档目录
    @return: 存在的覆盖文件，否则默认 config/watchlist.yaml
    """
    local_path = local_watchlist_path(data_dir)
    if local_path.exists():
        return local_path
    return DEFAULT_WATCHLIST_PATH


def load_watchlist(path: Path | None = None, *, data_dir: Path | None = None) -> dict:
    """加载 YAML 监视清单。

    @param path: 显式配置路径；为空则按 data_dir 解析覆盖
    @param data_dir: 归档目录（仅 path 为空时生效）
    @return: 原始配置字典
    """
    config_path = path or resolve_watchlist_path(data_dir)
    with config_path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if "funds" not in data or not isinstance(data["funds"], list):
        raise ValueError(f"watchlist missing funds list: {config_path}")
    return data


def watchlist_codes(path: Path | None = None, *, data_dir: Path | None = None) -> List[str]:
    """返回去重后的基金代码列表（保持配置顺序）。

    @param path: 配置路径
    @param data_dir: 归档目录（仅 path 为空时生效）
    @return: 代码列表
    """
    data = load_watchlist(path, data_dir=data_dir)
    codes: List[str] = []
    seen: Set[str] = set()
    for item in data["funds"]:
        code = str(item["fund_code"]).zfill(6)
        if code not in seen:
            codes.append(code)
            seen.add(code)
    return codes


def watchlist_meta(path: Path | None = None, *, data_dir: Path | None = None) -> Dict[str, dict]:
    """返回 code -> 元数据映射。

    @param path: 配置路径
    @param data_dir: 归档目录（仅 path 为空时生效）
    @return: 元数据字典
    """
    data = load_watchlist(path, data_dir=data_dir)
    meta: Dict[str, dict] = {}
    for item in data["funds"]:
        code = str(item["fund_code"]).zfill(6)
        meta[code] = {
            "fund_code": code,
            "fund_name": str(item.get("fund_name") or ""),
            "index_type": str(item.get("index_type") or ""),
        }
    return meta


def threshold_yuan(path: Path | None = None, *, data_dir: Path | None = None) -> float:
    """读取金额阈值。

    @param path: 配置路径
    @param data_dir: 归档目录（仅 path 为空时生效）
    @return: 阈值（元）
    """
    data = load_watchlist(path, data_dir=data_dir)
    value = data.get("threshold_yuan", DEFAULT_THRESHOLD_YUAN)
    return float(value)


def excluded_codes(path: Path | None = None, *, data_dir: Path | None = None) -> Set[str]:
    """配置中声明排除的代码。

    @param path: 配置路径
    @param data_dir: 归档目录（仅 path 为空时生效）
    @return: 排除集合
    """
    data = load_watchlist(path, data_dir=data_dir)
    raw = data.get("excluded_codes") or []
    return {str(code).zfill(6) for code in raw}


def save_local_watchlist_codes(
    codes: List[str],
    *,
    data_dir: Path | None = None,
) -> dict:
    """将代码列表写入 data/watchlist.local.yaml，不改动已提交的 config/watchlist.yaml。

    已知代码尽量保留原名称与指数类型（先读本地覆盖，再读仓库默认配置）。

    @param codes: 基金代码列表
    @param data_dir: 归档目录
    @return: 写入后的配置字典
    """
    normalized = _normalize_codes(codes)
    committed = load_watchlist(DEFAULT_WATCHLIST_PATH)
    local_path = local_watchlist_path(data_dir)
    prior_meta: Dict[str, dict] = {}
    if local_path.exists():
        prior_meta = watchlist_meta(local_path)
    committed_meta = watchlist_meta(DEFAULT_WATCHLIST_PATH)

    funds: List[dict] = []
    for code in normalized:
        meta = prior_meta.get(code) or committed_meta.get(code) or {
            "fund_code": code,
            "fund_name": "",
            "index_type": "",
        }
        funds.append(
            {
                "fund_code": code,
                "fund_name": str(meta.get("fund_name") or ""),
                "index_type": str(meta.get("index_type") or ""),
            }
        )

    payload = {
        "threshold_yuan": float(committed.get("threshold_yuan", DEFAULT_THRESHOLD_YUAN)),
        "excluded_codes": list(committed.get("excluded_codes") or []),
        "funds": funds,
        "_note": "本地覆盖文件（gitignore）。优先于 config/watchlist.yaml；删除本文件即回退默认清单。",
    }
    local_path.parent.mkdir(parents=True, exist_ok=True)
    with local_path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(payload, handle, allow_unicode=True, sort_keys=False)
    return payload


def watchlist_source(data_dir: Path | None = None) -> str:
    """当前生效清单来源。

    @param data_dir: 归档目录
    @return: local_override 或 committed
    """
    if local_watchlist_path(data_dir).exists():
        return "local_override"
    return "committed"


def _normalize_codes(codes: List[str]) -> List[str]:
    result: List[str] = []
    seen: Set[str] = set()
    for raw in codes:
        text = str(raw).strip()
        if not text:
            continue
        if text.isdigit():
            text = text.zfill(6)
        if len(text) != 6 or not text.isdigit():
            continue
        if text in seen:
            continue
        seen.add(text)
        result.append(text)
    return result
