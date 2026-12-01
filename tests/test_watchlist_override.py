from __future__ import annotations

from pathlib import Path

from qdii_limit.watchlist import (
    resolve_watchlist_path,
    save_local_watchlist_codes,
    watchlist_codes,
    watchlist_source,
)


def test_local_override_takes_precedence(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    assert watchlist_source(data_dir) == "committed"
    assert resolve_watchlist_path(data_dir).name == "watchlist.yaml"

    save_local_watchlist_codes(["019172", "017641"], data_dir=data_dir)
    assert watchlist_source(data_dir) == "local_override"
    assert resolve_watchlist_path(data_dir).name == "watchlist.local.yaml"
    assert watchlist_codes(data_dir=data_dir) == ["019172", "017641"]
