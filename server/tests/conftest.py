from __future__ import annotations

import sys
from pathlib import Path

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "server"))

from app.config import Settings  # noqa: E402


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        db_path=tmp_path / "dictionary.sqlite3",
        fixture_path=PROJECT_ROOT / "data" / "fixtures" / "dictionary.fixture.json",
        static_dir=None,
        translation_provider=None,
        libretranslate_url=None,
        libretranslate_api_key=None,
        mymemory_url="https://api.mymemory.translated.net",
        mymemory_email=None,
        translation_timeout_seconds=0.1,
    )
