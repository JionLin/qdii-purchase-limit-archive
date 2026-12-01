"""Asia/Shanghai 时间工具。"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from qdii_limit.constants import TZ_SHANGHAI


def now_shanghai() -> datetime:
    """当前上海时区时间。

    @return: aware datetime
    """
    return datetime.now(ZoneInfo(TZ_SHANGHAI))


def today_shanghai() -> str:
    """今日业务日 YYYY-MM-DD（上海）。

    @return: 日期字符串
    """
    return now_shanghai().date().isoformat()


def iso_shanghai(moment: datetime | None = None) -> str:
    """ISO8601（含时区偏移）。

    @param moment: 可选时刻
    @return: ISO 字符串
    """
    value = moment or now_shanghai()
    if value.tzinfo is None:
        value = value.replace(tzinfo=ZoneInfo(TZ_SHANGHAI))
    return value.isoformat(timespec="seconds")
