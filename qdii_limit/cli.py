"""命令行入口：fetch / import-anxinle / query。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from qdii_limit.fetch_em import snapshot_watchlist
from qdii_limit.import_anxinle import import_anxinle_csv
from qdii_limit.metrics import refresh_all_metrics
from qdii_limit.query import query_open_threshold
from qdii_limit.store import LimitArchive
from qdii_limit.watchlist import watchlist_codes


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="qdii-limit",
        description="场外 QDII 申购限额日档（东财快照 + 安鑫乐导入）",
    )
    parser.add_argument(
        "--data-dir",
        default=None,
        help="归档目录（默认 ./data）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    fetch_parser = sub.add_parser("fetch", help="抓取今日东财/AkShare 监视清单快照")
    fetch_parser.add_argument(
        "--as-of-date",
        default=None,
        help="业务日 YYYY-MM-DD（默认 Asia/Shanghai 今天）",
    )

    import_parser = sub.add_parser(
        "import-anxinle",
        help="导入安鑫乐历史 CSV（渠道=安鑫乐）",
    )
    import_parser.add_argument("csv_path", type=str, help="安鑫乐 CSV 路径")
    import_parser.add_argument(
        "--only-watchlist",
        action="store_true",
        help="仅导入默认监视清单中的代码",
    )
    import_parser.add_argument(
        "--source-url",
        default="",
        help="可选来源说明/URL",
    )

    query_parser = sub.add_parser(
        "query",
        help="查询开放且限额>=threshold_yuan（或不限）的基金日，展示 source_channel",
    )
    query_parser.add_argument("--from", dest="date_from", default=None)
    query_parser.add_argument("--to", dest="date_to", default=None)
    query_parser.add_argument("--channel", dest="source_channel", default=None)
    query_parser.add_argument(
        "--json",
        action="store_true",
        help="以 JSON 输出",
    )

    list_parser = sub.add_parser("list-watchlist", help="打印默认监视清单代码")
    _ = list_parser

    refresh_parser = sub.add_parser(
        "refresh-metrics",
        help="在线刷新 24 只被动美股指数母基金的费率、夏普率与跟踪误差",
    )
    _ = refresh_parser

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    archive = LimitArchive(Path(args.data_dir) if args.data_dir else None)

    if args.command == "fetch":
        count, day = snapshot_watchlist(as_of_date=args.as_of_date, archive=archive)
        print(f"fetched source_channel=东财 as_of_date={day} rows={count}")
        print(f"archive_csv={archive.csv_path}")
        print(f"archive_sqlite={archive.sqlite_path}")
        return 0

    if args.command == "import-anxinle":
        stats = import_anxinle_csv(
            args.csv_path,
            archive=archive,
            only_watchlist=args.only_watchlist,
            source_url=args.source_url,
        )
        print(json.dumps(stats, ensure_ascii=False, indent=2))
        return 0

    if args.command == "query":
        df = query_open_threshold(
            archive,
            date_from=args.date_from,
            date_to=args.date_to,
            source_channel=args.source_channel,
        )
        if args.json:
            print(df.to_json(orient="records", force_ascii=False, indent=2))
        else:
            if df.empty:
                print("no rows matched (is_open && meets_threshold_50)")
            else:
                print(df.to_string(index=False))
                print(f"\nrows={len(df)}")
        return 0

    if args.command == "list-watchlist":
        codes = watchlist_codes()
        print("\n".join(codes))
        print(f"count={len(codes)}", file=sys.stderr)
        return 0

    if args.command == "refresh-metrics":
        summary = refresh_all_metrics(archive.data_dir)
        print(
            f"refreshed count={summary['count']} updated_at={summary['updated_at']} "
            f"errors={len(summary.get('errors') or [])} path={summary['path']}"
        )
        return 0

    parser.error(f"unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
