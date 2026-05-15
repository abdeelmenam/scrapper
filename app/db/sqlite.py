import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class SQLiteStore:
    def __init__(self, db_path: str):
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)

        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            db_path,
            check_same_thread=False,
            isolation_level=None,
            timeout=30,
        )
        self._conn.row_factory = sqlite3.Row
        self._init_db()

    def _execute(self, query: str, params: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(query, params)

    def _executemany(self, query: str, params: Iterable[tuple]) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.executemany(query, params)

    def _init_db(self) -> None:
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute("PRAGMA busy_timeout=30000")
            self._conn.execute("PRAGMA temp_store=MEMORY")

            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS listings (
                    scraper_name TEXT NOT NULL,
                    listing_key TEXT NOT NULL,
                    title TEXT NOT NULL,
                    url TEXT NOT NULL,
                    price TEXT,
                    first_seen_at TEXT NOT NULL,
                    sent_at TEXT,
                    PRIMARY KEY (scraper_name, listing_key)
                )
                """
            )

            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS scrape_cycles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    scraper_name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    ended_at TEXT,
                    cycle_duration_seconds REAL,
                    scrape_duration_seconds REAL,
                    extracted_count INTEGER DEFAULT 0,
                    new_count INTEGER DEFAULT 0,
                    sent_count INTEGER DEFAULT 0,
                    memory_mb REAL,
                    error_message TEXT
                )
                """
            )

            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS failure_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    scraper_name TEXT,
                    context TEXT,
                    error_message TEXT,
                    traceback TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )

            self._conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_listings_scraper_seen
                ON listings(scraper_name, first_seen_at)
                """
            )

            self._conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_cycles_scraper_started
                ON scrape_cycles(scraper_name, started_at)
                """
            )

    def create_cycle(self, scraper_name: str) -> int:
        cursor = self._execute(
            """
            INSERT INTO scrape_cycles (scraper_name, status, started_at)
            VALUES (?, ?, ?)
            """,
            (scraper_name, "running", utc_now_iso()),
        )
        return int(cursor.lastrowid)

    def finish_cycle(
        self,
        cycle_id: int,
        status: str,
        cycle_duration_seconds: float,
        scrape_duration_seconds: float,
        extracted_count: int,
        new_count: int,
        sent_count: int,
        memory_mb: float,
        error_message: str | None = None,
    ) -> None:
        self._execute(
            """
            UPDATE scrape_cycles
            SET
                status=?,
                ended_at=?,
                cycle_duration_seconds=?,
                scrape_duration_seconds=?,
                extracted_count=?,
                new_count=?,
                sent_count=?,
                memory_mb=?,
                error_message=?
            WHERE id=?
            """,
            (
                status,
                utc_now_iso(),
                cycle_duration_seconds,
                scrape_duration_seconds,
                extracted_count,
                new_count,
                sent_count,
                memory_mb,
                error_message,
                cycle_id,
            ),
        )

    def insert_new_listings(self, scraper_name: str, listings: list[dict]) -> list[dict]:
        new_items: list[dict] = []
        now = utc_now_iso()

        with self._lock:
            for item in listings:
                cursor = self._conn.execute(
                    """
                    INSERT OR IGNORE INTO listings (
                        scraper_name,
                        listing_key,
                        title,
                        url,
                        price,
                        first_seen_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        scraper_name,
                        item["listing_key"],
                        item["title"],
                        item["url"],
                        item.get("price", "N/A"),
                        now,
                    ),
                )
                if cursor.rowcount == 1:
                    new_items.append(item)

        return new_items

    def mark_sent(self, scraper_name: str, listing_keys: list[str]) -> None:
        if not listing_keys:
            return

        now = utc_now_iso()

        self._executemany(
            """
            UPDATE listings
            SET sent_at=?
            WHERE scraper_name=? AND listing_key=?
            """,
            [(now, scraper_name, key) for key in listing_keys],
        )

    def log_failure(
        self,
        scraper_name: str | None,
        context: str,
        error_message: str,
        traceback_text: str,
    ) -> None:
        self._execute(
            """
            INSERT INTO failure_logs (
                scraper_name,
                context,
                error_message,
                traceback,
                created_at
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                scraper_name,
                context,
                error_message,
                traceback_text,
                utc_now_iso(),
            ),
        )

    def get_recent_errors(self, limit: int = 20) -> list[dict]:
        rows = self._execute(
            """
            SELECT scraper_name, context, error_message, created_at
            FROM failure_logs
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]

    def get_counts(self, scraper_name: str) -> dict:
        row = self._execute(
            """
            SELECT
                COUNT(*) AS total_listings,
                SUM(CASE WHEN sent_at IS NOT NULL THEN 1 ELSE 0 END) AS sent_listings
            FROM listings
            WHERE scraper_name=?
            """,
            (scraper_name,),
        ).fetchone()

        return {
            "total_listings": int(row["total_listings"] or 0),
            "sent_listings": int(row["sent_listings"] or 0),
        }

    def close(self) -> None:
        with self._lock:
            self._conn.close()
