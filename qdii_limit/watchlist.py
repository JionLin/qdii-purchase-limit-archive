"""监视清单加载。"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Set

import yaml

from qdii_limit.constants import DEFAULT_THRESHOLD_YUAN

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_WATCHLIST_PATH = REPO_ROOT / "config" / "watchlist.yaml"


def load_watchlist(path: Path | None = None) -> dict:
    """加载 YAML 监视清单。

    @param path: 配置路径，默认 config/watchlist.yaml
    @return: 原始配置字典
    """
    config_path = path or DEFAULT_WATCHLIST_PATH
    with config_path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if "funds" not in data or not isinstance(data["funds"], list):
        raise ValueError(f"watchlist missing funds list: {config_path}")
    return data


def watchlist_codes(path: Path | None = None) -> List[str]:
    """返回去重后的基金代码列表（保持配置顺序）。

    @param path: 配置路径
    @return: 代码列表
    """
    data = load_watchlist(path)
    codes: List[str] = []
    seen: Set[str] = set()
    for item in data["funds"]:
        code = str(item["fund_code"]).zfill(6)
        if code not in seen:
            codes.append(code)
            seen.add(code)
    return codes


def watchlist_meta(path: Path | None = None) -> Dict[str, dict]:
    """返回 code -> 元数据映射。

    @param path: 配置路径
    @return: 元数据字典
    """
    data = load_watchlist(path)
    meta: Dict[str, dict] = {}
    for item in data["funds"]:
        code = str(item["fund_code"]).zfill(6)
        meta[code] = {
            "fund_code": code,
            "fund_name": str(item.get("fund_name") or ""),
            "index_type": str(item.get("index_type") or ""),
        }
    return meta


def threshold_yuan(path: Path | None = None) -> float:
    """读取金额阈值。

    @param path: 配置路径
    @return: 阈值（元）
    """
    data = load_watchlist(path)
    value = data.get("threshold_yuan", DEFAULT_THRESHOLD_YUAN)
    return float(value)


def excluded_codes(path: Path | None = None) -> Set[str]:
    """配置中声明排除的代码。

    @param path: 配置路径
    @return: 排除集合
    """
    data = load_watchlist(path)
    raw = data.get("excluded_codes") or []
    return {str(code).zfill(6) for code in raw}
