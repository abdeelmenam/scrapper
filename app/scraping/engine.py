import asyncio
import logging
import time
import traceback
from datetime import datetime, timezone

from app.core.runtime_state import RuntimeState, current_memory_mb, utc_now_iso
from app.db.sqlite import SQLiteStore
from app.notifications.telegram import TelegramNotifier
from app.scraping.base import BaseScraper
from app.scraping.browser import BrowserManager

logger = logging.getLogger(__name__)


class ScraperEngine:
    def __init__(
        self,
        scrapers: dict[str, BaseScraper],
        browser_manager: BrowserManager,
        store: SQLiteStore,
        notifier: TelegramNotifier,
        state: RuntimeState,
    ):
        self.scrapers = scrapers
        self.browser_manager = browser_manager
        self.store = store
        self.notifier = notifier
        self.state = state
        self._tasks: dict[str, asyncio.Task] = {}
        self._stop_events: dict[str, asyncio.Event] = {}
        self._restart_backoff_seconds: dict[str, int] = {}

    async def initialize_statuses(self) -> None:
        for name in self.scrapers:
            await self.state.ensure_scraper(name)

    async def start(self, scraper_name: str) -> None:
        if scraper_name not in self.scrapers:
            raise ValueError(f"Unknown scraper: {scraper_name}")

        task = self._tasks.get(scraper_name)

        if task and not task.done():
            logger.info("Scraper already running | scraper=%s", scraper_name)
            return

        stop_event = asyncio.Event()
        self._stop_events[scraper_name] = stop_event

        task = asyncio.create_task(self._run_loop(scraper_name, stop_event))
        self._tasks[scraper_name] = task

        await self.state.update_scraper(
            scraper_name,
            status="running",
            current_cycle_status="starting",
            last_error=None,
        )

        logger.info("Scraper started | scraper=%s", scraper_name)

    async def stop(self, scraper_name: str) -> None:
        event = self._stop_events.get(scraper_name)
        if event:
            event.set()

        await self.state.update_scraper(
            scraper_name,
            status="stopping",
            current_cycle_status="stopping",
        )

        task = self._tasks.get(scraper_name)
        if task:
            try:
                await asyncio.wait_for(task, timeout=15)
            except asyncio.TimeoutError:
                task.cancel()

        await self.state.update_scraper(
            scraper_name,
            status="stopped",
            current_cycle_status="idle",
        )

        logger.info("Scraper stopped | scraper=%s", scraper_name)

    async def stop_all(self) -> None:
        for scraper_name in list(self.scrapers):
            await self.stop(scraper_name)

    async def _run_loop(self, scraper_name: str, stop_event: asyncio.Event) -> None:
        scraper = self.scrapers[scraper_name]
        self._restart_backoff_seconds.setdefault(scraper_name, 5)

        while not stop_event.is_set():
            cycle_started = time.perf_counter()
            cycle_id = self.store.create_cycle(scraper_name)

            extracted_count = 0
            new_count = 0
            sent_count = 0
            scrape_duration = 0.0
            error_message = None

            try:
                await self.state.update_scraper(
                    scraper_name,
                    status="running",
                    current_cycle_status="scraping",
                    memory_mb=current_memory_mb(),
                )

                scrape_started = time.perf_counter()
                listings = await scraper.scrape(self.browser_manager)
                scrape_duration = round(time.perf_counter() - scrape_started, 3)

                extracted_count = len(listings)

                await self.state.update_scraper(
                    scraper_name,
                    current_cycle_status="saving",
                    extracted_listings=extracted_count,
                    scrape_duration_seconds=scrape_duration,
                )

                new_items = self.store.insert_new_listings(scraper_name, listings)
                new_count = len(new_items)

                await self.state.update_scraper(
                    scraper_name,
                    current_cycle_status="notifying",
                    new_listings=new_count,
                )

                messages = [scraper.build_message(item) for item in new_items]
                sent_count = await self.notifier.send_many(messages)

                if sent_count:
                    self.store.mark_sent(
                        scraper_name,
                        [item["listing_key"] for item in new_items],
                    )

                cycle_duration = round(time.perf_counter() - cycle_started, 3)

                self.store.finish_cycle(
                    cycle_id=cycle_id,
                    status="success",
                    cycle_duration_seconds=cycle_duration,
                    scrape_duration_seconds=scrape_duration,
                    extracted_count=extracted_count,
                    new_count=new_count,
                    sent_count=sent_count,
                    memory_mb=current_memory_mb(),
                )

                await self.state.update_scraper(
                    scraper_name,
                    status="running",
                    current_cycle_status="idle",
                    last_scrape_time=utc_now_iso(),
                    last_success_time=utc_now_iso(),
                    last_telegram_send_time=self.notifier.last_success_time,
                    extracted_listings=extracted_count,
                    new_listings=new_count,
                    sent_listings=sent_count,
                    cycle_duration_seconds=cycle_duration,
                    scrape_duration_seconds=scrape_duration,
                    last_error=None,
                    memory_mb=current_memory_mb(),
                )

                self._restart_backoff_seconds[scraper_name] = 5

                logger.info(
                    "Cycle completed | scraper=%s | extracted=%s | new=%s | sent=%s | scrape_duration=%ss | cycle_duration=%ss | memory_mb=%s",
                    scraper_name,
                    extracted_count,
                    new_count,
                    sent_count,
                    scrape_duration,
                    cycle_duration,
                    current_memory_mb(),
                )

            except Exception as error:
                error_message = str(error)
                tb = traceback.format_exc()

                logger.error(
                    "Cycle failed | scraper=%s | error=%s",
                    scraper_name,
                    error_message,
                )
                logger.debug(tb)

                self.store.log_failure(
                    scraper_name=scraper_name,
                    context="scrape_cycle",
                    error_message=error_message,
                    traceback_text=tb,
                )

                cycle_duration = round(time.perf_counter() - cycle_started, 3)

                self.store.finish_cycle(
                    cycle_id=cycle_id,
                    status="error",
                    cycle_duration_seconds=cycle_duration,
                    scrape_duration_seconds=scrape_duration,
                    extracted_count=extracted_count,
                    new_count=new_count,
                    sent_count=sent_count,
                    memory_mb=current_memory_mb(),
                    error_message=error_message,
                )

                current_status = await self.state.get_status(scraper_name)
                previous_errors = (current_status or {}).get("errors_count", 0)

                await self.state.update_scraper(
                    scraper_name,
                    status="error",
                    current_cycle_status="recovering",
                    errors_count=previous_errors + 1,
                    last_error=error_message,
                    memory_mb=current_memory_mb(),
                )

                await self.browser_manager.reset_page(scraper_name)

                backoff = self._restart_backoff_seconds.get(scraper_name, 5)
                self._restart_backoff_seconds[scraper_name] = min(backoff * 2, 120)

                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=backoff)
                except asyncio.TimeoutError:
                    pass

            try:
                await asyncio.wait_for(
                    stop_event.wait(),
                    timeout=scraper.interval_seconds,
                )
            except asyncio.TimeoutError:
                pass

        await self.state.update_scraper(
            scraper_name,
            status="stopped",
            current_cycle_status="idle",
        )
