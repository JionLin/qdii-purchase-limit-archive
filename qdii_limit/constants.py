"""渠道与阈值等常量。"""

from __future__ import annotations

SOURCE_CHANNEL_EM = "东财"
SOURCE_CHANNEL_AXL = "安鑫乐"

SOURCE_API_EM = "akshare.fund_purchase_em"
SOURCE_URL_EM = "https://fund.eastmoney.com/Fund_sgzt_bzdm.html"

# 东财「无限额」在 AkShare 中常被解析为极大浮点数
EM_UNLIMITED_AMOUNT_THRESHOLD = 1.0e10

DEFAULT_THRESHOLD_YUAN = 10.0

TZ_SHANGHAI = "Asia/Shanghai"

ARCHIVE_CSV_NAME = "daily_limits.csv"
ARCHIVE_SQLITE_NAME = "daily_limits.sqlite3"

CORE_COLUMNS = [
    "as_of_date",
    "fund_code",
    "fund_name",
    "status_raw",
    "limit_raw",
    "limit_amount",
    "limit_unlimited",
    "is_open",
    "meets_threshold_50",
    "source_channel",
    "source_api",
    "source_url",
    "fetched_at",
    "agency_status",
    "agency_limit",
    "direct_status",
    "direct_limit",
    "index_type",
]
