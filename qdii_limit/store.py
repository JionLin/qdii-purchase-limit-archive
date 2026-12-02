"""CSV（UTF-8 BOM）+ SQLite 双写归档；同日同渠道覆盖。"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Iterable, List, Optional, Sequence

import pandas as pd

from qdii_limit.constants import ARCHIVE_CSV_NAME, ARCHIVE_SQLITE_NAME, CORE_COLUMNS
from qdii_limit.normalize import meets_threshold

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA_DIR = REPO_ROOT / "data"


class LimitArchive:
    """本地限额归档。"""

    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = Path(data_dir) if data_dir else DEFAULT_DATA_DIR
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.csv_path = self.data_dir / ARCHIVE_CSV_NAME
        self.sqlite_path = self.data_dir / ARCHIVE_SQLITE_NAME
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
        """读取全部归档行。

        @return: DataFrame
        """
        if self.csv_path.exists():
            df = pd.read_csv(self.csv_path, dtype=str, keep_default_na=False)
            return self._coerce_types(df)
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
        """按 (as_of_date, source_channel) 分组覆盖写入。

        @param rows: 归一化行（可跨多日）
        @return: 写入总行数
        """
        if not rows:
            return 0
        df = pd.DataFrame(list(rows))
        total = 0
        for (as_of_date, source_channel), group in df.groupby(
            ["as_of_date", "source_channel"], sort=False
        ):
            total += self.upsert_day_channel(
                group.to_dict(orient="records"),
                as_of_date=str(as_of_date),
                source_channel=str(source_channel),
            )
        return total

    def recompute_meets_threshold(self, threshold: float) -> int:
        """按给定阈值重算全部行的 meets_threshold_50 并整体写回（CSV + SQLite）。

        @param threshold: 金额阈值（元，含等号）
        @return: 重算行数
        """
        df = self.read_all()
        if df.empty:
            return 0
        df["meets_threshold_50"] = [
            meets_threshold(
                is_open=bool(is_open),
                limit_amount=None if pd.isna(amount) else float(amount),
                limit_unlimited=bool(unlimited),
                threshold=threshold,
            )
            for is_open, amount, unlimited in zip(
                df["is_open"], df["limit_amount"], df["limit_unlimited"]
            )
        ]
        self._write_all(df)
        return int(len(df))

    def _write_all(self, df: pd.DataFrame) -> None:
        ordered = self._coerce_types(df)
        if not ordered.empty:
            ordered = ordered.sort_values(
                by=["as_of_date", "source_channel", "fund_code"],
                kind="mergesort",
            ).reset_index(drop=True)

        # Excel 友好：UTF-8 BOM
        ordered.to_csv(self.csv_path, index=False, encoding="utf-8-sig")

        with sqlite3.connect(self.sqlite_path) as conn:
            conn.execute("DELETE FROM daily_limits")
            if not ordered.empty:
                persist = ordered.copy()
                for flag in ("limit_unlimited", "is_open", "meets_threshold_50"):
                    persist[flag] = persist[flag].map(lambda value: 1 if bool(value) else 0)
                persist.to_sql("daily_limits", conn, if_exists="append", index=False)
            conn.commit()

    def query(
        self,
        *,
        only_open_and_threshold: bool = True,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        source_channel: Optional[str] = None,
        fund_codes: Optional[Iterable[str]] = None,
    ) -> pd.DataFrame:
        """查询归档。

        @param only_open_and_threshold: 仅 is_open 且 meets_threshold_50
        @param date_from: 起始日（含）
        @param date_to: 结束日（含）
        @param source_channel: 渠道过滤
        @param fund_codes: 代码过滤
        @return: 结果 DataFrame
        """
        df = self.read_all()
        if df.empty:
            return df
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
