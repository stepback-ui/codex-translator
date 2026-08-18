from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MYMEMORY_URL = "https://api.mymemory.translated.net"


@dataclass(frozen=True, slots=True)
class Settings:
    db_path: Path
    fixture_path: Path
    static_dir: Path | None
    translation_provider: str | None
    libretranslate_url: str | None
    libretranslate_api_key: str | None
    mymemory_url: str
    mymemory_email: str | None
    translation_timeout_seconds: float

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv(PROJECT_ROOT / ".env")
        static_value = os.getenv("APP_STATIC_DIR")
        endpoint = os.getenv("LIBRETRANSLATE_URL", "").strip().rstrip("/")
        provider = os.getenv("TRANSLATION_PROVIDER", "").strip().lower()
        mymemory_url = os.getenv("MYMEMORY_URL", DEFAULT_MYMEMORY_URL).strip().rstrip("/")
        return cls(
            db_path=Path(
                os.getenv(
                    "APP_DB_PATH",
                    PROJECT_ROOT / "data" / "runtime" / "dictionary.sqlite3",
                )
            ),
            fixture_path=Path(
                os.getenv(
                    "APP_FIXTURE_PATH",
                    PROJECT_ROOT / "data" / "fixtures" / "dictionary.fixture.json",
                )
            ),
            static_dir=Path(static_value) if static_value else None,
            translation_provider=provider or None,
            libretranslate_url=endpoint or None,
            libretranslate_api_key=os.getenv("LIBRETRANSLATE_API_KEY") or None,
            mymemory_url=mymemory_url or DEFAULT_MYMEMORY_URL,
            mymemory_email=os.getenv("MYMEMORY_EMAIL") or None,
            translation_timeout_seconds=float(
                os.getenv("TRANSLATION_TIMEOUT_SECONDS", "15")
            ),
        )
