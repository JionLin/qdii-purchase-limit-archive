from __future__ import annotations

from pathlib import Path

import pytest

from qdii_limit.store import LimitArchive

FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture
def tmp_archive(tmp_path: Path) -> LimitArchive:
    return LimitArchive(tmp_path / "archive")


@pytest.fixture
def anxinle_sample_csv() -> Path:
    return FIXTURES / "anxinle_sample.csv"


@pytest.fixture
def anxinle_official_csv() -> Path:
    return FIXTURES / "anxinle_official_wording.csv"
