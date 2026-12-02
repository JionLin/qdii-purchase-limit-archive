from __future__ import annotations

import yaml

from qdii_limit.constants import DEFAULT_THRESHOLD_YUAN
from qdii_limit.watchlist import (
    excluded_codes,
    save_local_watchlist_codes,
    threshold_yuan,
    watchlist_codes,
)


def test_threshold_comes_from_committed_config() -> None:
    assert threshold_yuan() == 10.0


def test_local_override_does_not_shadow_threshold(tmp_path) -> None:
    save_local_watchlist_codes(["019172"], data_dir=tmp_path)
    local = yaml.safe_load((tmp_path / "watchlist.local.yaml").read_text(encoding="utf-8"))
    assert "threshold_yuan" not in local
    assert threshold_yuan() == 10.0


def test_default_threshold_constant_matches_committed_config() -> None:
    assert DEFAULT_THRESHOLD_YUAN == threshold_yuan()


def test_watchlist_has_57_and_excludes_active_and_etf() -> None:
    codes = watchlist_codes()
    assert len(codes) == 57
    assert len(set(codes)) == 57

    forbidden = {"017436", "017437", "513100"}
    assert forbidden.isdisjoint(set(codes))
    assert forbidden.issubset(excluded_codes())

    # equal-weight S&P names stay in list
    assert "096001" in codes
    assert "008401" in codes
