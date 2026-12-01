from __future__ import annotations

from qdii_limit.watchlist import excluded_codes, watchlist_codes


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
