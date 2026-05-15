import asyncio
from collections import deque
from dataclasses import dataclass, asdict, field
from datetime import datetime, timezone
from typing import Any

import psutil


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def current_memory_mb() -> float:
    process = psutil.Process()
    return round(process.memory_info().rss / 1024 / 1024, 2)


@dataclass
class ScraperStatus:
    name: str
    status: str = "stopped"  # stopped, running, stopping, error
    current_cycle_status: str = "idle"
    last_scrape_time: str | None = None
    last_success_time: str | None = None
    last_telegram_send_time: str | None = None
    extracted_listings: int = 0
    new_listings: int = 0
    sent_listings: int = 0
    errors_count: int = 0
    last_error: str | None = None
    cycle_duration_seconds: float | None = None
    scrape_duration_seconds: float | None = None
    memory_mb: float = 0.0
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["memory_mb"] = current_memory_mb()
        return data


class RuntimeState:
    def __init__(self, max_logs: int = 1000):
        self._statuses: dict[str, ScraperStatus] = {}
        self._logs: deque[str] = deque(maxlen=max_logs)
        self._lock = asyncio.Lock()

    async def ensure_scraper(self, name: str) -> None:
        async with self._lock:
            self._statuses.setdefault(name, ScraperStatus(name=name))

    async def update_scraper(self, name: str, **kwargs: Any) -> None:
        async with self._lock:
            status = self._statuses.setdefault(name, ScraperStatus(name=name))
            for key, value in kwargs.items():
                if hasattr(status, key):
                    setattr(status, key, value)
                else:
                    status.extra[key] = value
            status.memory_mb = current_memory_mb()

    async def get_statuses(self) -> list[dict[str, Any]]:
        async with self._lock:
            return [status.to_dict() for status in self._statuses.values()]

    async def get_status(self, name: str) -> dict[str, Any] | None:
        async with self._lock:
            status = self._statuses.get(name)
            return status.to_dict() if status else None

    def add_log_sync(self, line: str) -> None:
        self._logs.append(line)

    async def get_logs(self, limit: int = 300) -> list[str]:
        async with self._lock:
            return list(self._logs)[-limit:]
