"""CSV（UTF-8 BOM）+ SQLite 双写归档；同日同渠道覆盖。"""

from __future__ import annotations

import os
import sqlite3
import tempfile
import threading
from pathlib import Path
from typing import Iterable, Optional, Sequence

import pandas as pd

from qdii_limit.constants import ARCHIVE_CSV_NAME, ARCHIVE_SQLITE_NAME, CORE_COLUMNS
from qdii_limit.normalize import meets_threshold
from qdii_limit.watchlist import threshold_yuan

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = REPO_ROOT / "data"


def apply_threshold_flags(df: pd.DataFrame, threshold: Optional[float] = None) -> pd.DataFrame:
    """按实时金额阈值动态重算 DataFrame 的 meets_threshold_50 列（不改原对象）。

    @param df: 归档 DataFrame
    @param threshold: 金额阈值（元）；为空时读取 config/watchlist.yaml
    @return: 含最新达标标记的 DataFrame 副本
    """
    if df.empty:
        return df.copy()
    effective = float(threshold_yuan() if threshold is None else threshold)
    out = df.copy()
    out["meets_threshold_50"] = [
        meets_threshold(
            is_open=bool(is_open),
            limit_amount=None if pd.isna(amount) else float(amount),
            limit_unlimited=bool(unlimited),
            threshold=effective,
        )
        for is_open, amount, unlimited in zip(
            out["is_open"], out["limit_amount"], out["limit_unlimited"]
        )
    ]
    return out


class LimitArchive:
    """本地限额归档（带线程写锁、原子写 CSV 与轻量读缓存）。"""

    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = Path(data_dir) if data_dir else DEFAULT_DATA_DIR
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.csv_path = self.data_dir / ARCHIVE_CSV_NAME
        self.sqlite_path = self.data_dir / ARCHIVE_SQLITE_NAME
        self._lock = threading.RLock()
        self._cache_key: Optional[tuple[int, int]] = None
        self._cache_df: Optional[pd.DataFrame] = None
        self._ensure_sqlite()

    def _ensure_sqlite(self) -> None:
        with sqlite3.connect(self.sqlite_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS daily_limits (
                    as_of_date TEXT NOT NULL,
                    fund_code TEXT NOT NULL,
                    fund_name TEXT,
                    status_raw TEXT,
                    limit_raw TEXT,
                    limit_amount REAL,
                    limit_unlimited INTEGER NOT NULL,
                    is_open INTEGER NOT NULL,
                    meets_threshold_50 INTEGER NOT NULL,
                    source_channel TEXT NOT NULL,
                    source_api TEXT,
                    source_url TEXT,
                    fetched_at TEXT,
                    agency_status TEXT,
                    agency_limit TEXT,
                    direct_status TEXT,
                    direct_limit TEXT,
                    index_type TEXT,
                    PRIMARY KEY (as_of_date, fund_code, source_channel)
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_daily_limits_query
                ON daily_limits (source_channel, is_open, meets_threshold_50, as_of_date)
                """
            )
            conn.commit()

    def read_all(self) -> pd.DataFrame:
        """读取全部归档行；CSV 未变更时命中内存缓存。

        @return: DataFrame 副本
        """
        with self._lock:
            if self.csv_path.exists():
                stat = self.csv_path.stat()
                key = (stat.st_mtime_ns, stat.st_size)
                if self._cache_key == key and self._cache_df is not None:
                    return self._cache_df.copy()
                df = pd.read_csv(self.csv_path, dtype=str, keep_default_na=False)
                coerced = self._coerce_types(df)
                self._cache_key = key
                self._cache_df = coerced
                return coerced.copy()
            with sqlite3.connect(self.sqlite_path) as conn:
                df = pd.read_sql_query("SELECT * FROM daily_limits", conn)
            if df.empty:
                return pd.DataFrame(columns=CORE_COLUMNS)
            return self._coerce_types(df)

    @staticmethod
    def _coerce_types(df: pd.DataFrame) -> pd.DataFrame:
        if df.empty:
            return pd.DataFrame(columns=CORE_COLUMNS)
        out = df.copy()
        for col in CORE_COLUMNS:
            if col not in out.columns:
                out[col] = "" if col not in {
                    "limit_amount",
                    "limit_unlimited",
                    "is_open",
                    "meets_threshold_50",
                } else None
        out["limit_amount"] = pd.to_numeric(out["limit_amount"], errors="coerce")
        for flag in ("limit_unlimited", "is_open", "meets_threshold_50"):
            out[flag] = out[flag].map(lambda value: bool(_to_bool(value)))
        return out[CORE_COLUMNS]

    def upsert_day_channel(self, rows: Sequence[dict], *, as_of_date: str, source_channel: str) -> int:
        """覆盖写入某一交易日 + 某一获取渠道的全部行，不影响其他日期/渠道。

        @param rows: 归一化行
        @param as_of_date: 业务日 YYYY-MM-DD
        @param source_channel: 获取渠道
        @return: 写入行数
        """
        if not as_of_date:
            raise ValueError("as_of_date is required")
        if not source_channel:
            raise ValueError("source_channel is required")

        with self._lock:
            new_df = self._coerce_types(pd.DataFrame(list(rows)))
            if not new_df.empty:
                new_df["as_of_date"] = as_of_date
                new_df["source_channel"] = source_channel

            existing = self.read_all()
            if existing.empty:
                kept = new_df.copy()
            else:
                mask = ~(
                    (existing["as_of_date"] == as_of_date)
                    & (existing["source_channel"] == source_channel)
                )
                retained = existing.loc[mask].copy()
                if retained.empty:
                    kept = new_df.copy()
                elif new_df.empty:
                    kept = retained
                else:
                    kept = pd.concat([retained, new_df], ignore_index=True)

            self._write_all(kept)
            return int(len(new_df))

    def upsert_rows(self, rows: Sequence[dict]) -> int:
        """按 (as_of_date, source_channel) 批量覆盖写入（单次落盘）。

        @param rows: 归一化行（可跨多日）
        @return: 写入总行数
        """
        if not rows:
            return 0
        with self._lock:
            new_df = self._coerce_types(pd.DataFrame(list(rows)))
            if new_df.empty:
                return 0
            if (new_df["as_of_date"].astype(str).str.strip() == "").any():
                raise ValueError("as_of_date is required")
            if (new_df["source_channel"].astype(str).str.strip() == "").any():
                raise ValueError("source_channel is required")

            existing = self.read_all()
            if existing.empty:
                kept = new_df.copy()
            else:
                replace_keys = set(
                    zip(new_df["as_of_date"].astype(str), new_df["source_channel"].astype(str))
                )
                keep_mask = [
                    (str(d), str(c)) not in replace_keys
                    for d, c in zip(existing["as_of_date"], existing["source_channel"])
                ]
                retained = existing.loc[keep_mask].copy()
                kept = new_df.copy() if retained.empty else pd.concat([retained, new_df], ignore_index=True)

            self._write_all(kept)
            return int(len(new_df))

    def recompute_meets_threshold(self, threshold: float) -> int:
        """按给定阈值重算全部行的 meets_threshold_50 并整体写回（CSV + SQLite）。

        @param threshold: 金额阈值（元，含等号）
        @return: 重算行数
        """
        with self._lock:
            df = self.read_all()
            if df.empty:
                return 0
            updated = apply_threshold_flags(df, threshold=threshold)
            self._write_all(updated)
            return int(len(updated))

    def _write_all(self, df: pd.DataFrame) -> None:
        ordered = self._coerce_types(df)
        if not ordered.empty:
            ordered = ordered.sort_values(
                by=["as_of_date", "source_channel", "fund_code"],
                kind="mergesort",
            ).reset_index(drop=True)

        # 原子写入 CSV（UTF-8 BOM，Excel 友好），避免并发读到半截文件
        tmp_fd, tmp_name = tempfile.mkstemp(
            prefix=".daily_limits.",
            suffix=".tmp",
            dir=str(self.data_dir),
        )
        os.close(tmp_fd)
        tmp_path = Path(tmp_name)
        try:
            ordered.to_csv(tmp_path, index=False, encoding="utf-8-sig")
            os.replace(tmp_path, self.csv_path)
        finally:
            tmp_path.unlink(missing_ok=True)

        with sqlite3.connect(self.sqlite_path) as conn:
            conn.execute("DELETE FROM daily_limits")
            if not ordered.empty:
                persist = ordered.copy()
                for flag in ("limit_unlimited", "is_open", "meets_threshold_50"):
                    persist[flag] = persist[flag].map(lambda value: 1 if bool(value) else 0)
                persist.to_sql("daily_limits", conn, if_exists="append", index=False)
            conn.commit()

        stat = self.csv_path.stat()
        self._cache_key = (stat.st_mtime_ns, stat.st_size)
        self._cache_df = ordered.copy()

    def query(
        self,
        *,
        only_open_and_threshold: bool = True,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        source_channel: Optional[str] = None,
        fund_codes: Optional[Iterable[str]] = None,
        threshold: Optional[float] = None,
    ) -> pd.DataFrame:
        """查询归档；达标标记按实时阈值动态计算。

        @param only_open_and_threshold: 仅 is_open 且满足阈值
        @param date_from: 起始日（含）
        @param date_to: 结束日（含）
        @param source_channel: 渠道过滤
        @param fund_codes: 代码过滤
        @param threshold: 可选金额阈值，默认读 config/watchlist.yaml
        @return: 结果 DataFrame
        """
        df = self.read_all()
        if df.empty:
            return df
        df = apply_threshold_flags(df, threshold=threshold)
        if only_open_and_threshold:
            df = df[df["is_open"] & df["meets_threshold_50"]]
        if date_from:
            df = df[df["as_of_date"] >= date_from]
        if date_to:
            df = df[df["as_of_date"] <= date_to]
        if source_channel:
            df = df[df["source_channel"] == source_channel]
        if fund_codes:
            code_set = {str(code).zfill(6) for code in fund_codes}
            df = df[df["fund_code"].isin(code_set)]
        return df.reset_index(drop=True)


def _to_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    text = str(value).strip().lower()
    return text in {"1", "true", "t", "yes", "y", "是"}
