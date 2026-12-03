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

# 已核实公告：各类份额申购额度分别计算（不共用）。按母基金及兄弟份额代码写死；
# 未列入的基金显示「—」，不做自动抓公告、不猜测。
QUOTA_NOT_SHARED_CODES = frozenset(
    {
        "096001",
        "008401",  # 大成标普500等权重
        "017641",
        "019305",  # 摩根标普500
        "016452",
        "016453",
        "021000",  # 南方纳斯达克100
        "019172",
        "019173",  # 摩根纳斯达克100
        "019736",
        "019737",  # 宝盈纳斯达克100
        "539001",
        "012752",
        "023422",  # 建信纳斯达克100
    }
)
QUOTA_SHARED_DISPLAY_NOT_SHARED = "不共用"
QUOTA_SHARED_DISPLAY_UNKNOWN = "—"


def resolve_quota_shared_display(fund_code: str) -> str:
    """按基金代码解析「额度是否共用」展示值；仅返回已核实结论或未知占位。

    @param fund_code: 母基金或兄弟份额代码
    @return: 「不共用」或「—」
    """
    code = str(fund_code or "").strip().zfill(6)
    if code in QUOTA_NOT_SHARED_CODES:
        return QUOTA_SHARED_DISPLAY_NOT_SHARED
    return QUOTA_SHARED_DISPLAY_UNKNOWN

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
