import logging
from urllib.parse import urlparse

from playwright.async_api import BrowserContext, Page, async_playwright

from app.core.config import Settings

logger = logging.getLogger(__name__)


ANALYTICS_HOST_KEYWORDS = (
    "google-analytics",
    "googletagmanager",
    "doubleclick",
    "facebook",
    "hotjar",
    "segment",
    "mixpanel",
    "clarity",
    "newrelic",
    "adservice",
    "adsystem",
    "scorecardresearch",
)


class BrowserManager:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._playwright = None
        self._context: BrowserContext | None = None
        self._pages: dict[str, Page] = {}

    async def start(self) -> None:
        if self._context is not None:
            return

        self._playwright = await async_playwright().start()

        launch_options = {
            "headless": self.settings.browser_headless,
            "viewport": {"width": 1365, "height": 768},
            "user_agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            "locale": "en-US",
            "timezone_id": "Africa/Cairo",
            "args": [
                "--disable-blink-features=AutomationControlled",
                "--disable-dev-shm-usage",
                "--no-sandbox",
                "--disable-gpu",
                "--disable-background-timer-throttling",
                "--disable-backgrounding-occluded-windows",
                "--disable-renderer-backgrounding",
            ],
        }

        if self.settings.proxy:
            launch_options["proxy"] = {"server": self.settings.proxy}

        self._context = await self._playwright.chromium.launch_persistent_context(
            user_data_dir=self.settings.browser_profile_dir,
            **launch_options,
        )

        self._context.set_default_timeout(self.settings.browser_timeout_ms)
        self._context.set_default_navigation_timeout(self.settings.browser_timeout_ms)

        await self._context.route("**/*", self._route_filter)

        logger.info(
            "Persistent browser started | headless=%s | profile=%s",
            self.settings.browser_headless,
            self.settings.browser_profile_dir,
        )

    async def _route_filter(self, route, request) -> None:
        resource_type = request.resource_type
        host = urlparse(request.url).netloc.lower()

        blocked_resource_types = set()

        if self.settings.block_images:
            blocked_resource_types.add("image")
        if self.settings.block_fonts:
            blocked_resource_types.add("font")
        if self.settings.block_media:
            blocked_resource_types.add("media")

        should_block = resource_type in blocked_resource_types

        if self.settings.block_analytics and any(
            keyword in host for keyword in ANALYTICS_HOST_KEYWORDS
        ):
            should_block = True

        if should_block:
            await route.abort()
            return

        await route.continue_()

    async def get_page(self, scraper_name: str) -> Page:
        await self.start()

        assert self._context is not None

        page = self._pages.get(scraper_name)

        if page and not page.is_closed():
            return page

        page = await self._context.new_page()
        self._pages[scraper_name] = page

        await page.add_init_script(
            """
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined
            });
            """
        )

        logger.info("Page created for scraper=%s", scraper_name)
        return page

    async def reset_page(self, scraper_name: str) -> None:
        page = self._pages.pop(scraper_name, None)

        if page and not page.is_closed():
            try:
                await page.close()
            except Exception:
                logger.exception("Failed to close page | scraper=%s", scraper_name)

        await self.get_page(scraper_name)

    async def close(self) -> None:
        for page in list(self._pages.values()):
            try:
                if not page.is_closed():
                    await page.close()
            except Exception:
                pass

        self._pages.clear()

        if self._context:
            await self._context.close()
            self._context = None

        if self._playwright:
            await self._playwright.stop()
            self._playwright = None

        logger.info("Browser closed")
