import os
from dataclasses import dataclass
from pathlib import Path


def env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def env_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if not value:
        return default
    try:
        return int(value)
    except ValueError:
        return default


def env_list(name: str, default: str = "") -> list[str]:
    raw = os.getenv(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass(frozen=True)
class Settings:
    log_level: str
    sqlite_db_path: str

    browser_headless: bool
    browser_profile_dir: str
    browser_timeout_ms: int
    block_images: bool
    block_fonts: bool
    block_media: bool
    block_analytics: bool
    proxy: str

    telegram_bot_token: str
    telegram_chat_ids: list[str]
    telegram_concurrency: int

    enabled_scrapers: list[str]
    default_check_interval_seconds: int

    machinerytrader_url: str
    machinerytrader_interval_seconds: int

    @classmethod
    def load(cls) -> "Settings":
        sqlite_db_path = os.getenv("SQLITE_DB_PATH", "data/scraper.db")
        browser_profile_dir = os.getenv("BROWSER_PROFILE_DIR", "data/browser-profile")

        Path(sqlite_db_path).parent.mkdir(parents=True, exist_ok=True)
        Path(browser_profile_dir).mkdir(parents=True, exist_ok=True)

        return cls(
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
            sqlite_db_path=sqlite_db_path,

            browser_headless=env_bool("BROWSER_HEADLESS", False),
            browser_profile_dir=browser_profile_dir,
            browser_timeout_ms=env_int("BROWSER_TIMEOUT_MS", 45000),
            block_images=env_bool("BLOCK_IMAGES", True),
            block_fonts=env_bool("BLOCK_FONTS", True),
            block_media=env_bool("BLOCK_MEDIA", True),
            block_analytics=env_bool("BLOCK_ANALYTICS", True),
            proxy=os.getenv("PROXY", "").strip(),

            telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
            telegram_chat_ids=env_list("TELEGRAM_CHAT_IDS", ""),
            telegram_concurrency=env_int("TELEGRAM_CONCURRENCY", 4),

            enabled_scrapers=env_list("ENABLED_SCRAPERS", "machinerytrader"),
            default_check_interval_seconds=env_int("DEFAULT_CHECK_INTERVAL_SECONDS", 300),

            machinerytrader_url=os.getenv("MACHINERYTRADER_URL", "").strip(),
            machinerytrader_interval_seconds=env_int(
                "MACHINERYTRADER_INTERVAL_SECONDS",
                env_int("DEFAULT_CHECK_INTERVAL_SECONDS", 300),
            ),
        )
