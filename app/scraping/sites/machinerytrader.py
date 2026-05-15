import hashlib
import logging
import re
from urllib.parse import urljoin, urlparse, urlunparse

from selectolax.parser import HTMLParser

from app.scraping.base import BaseScraper

logger = logging.getLogger(__name__)


CLOUDFLARE_MARKERS = (
    "just a moment",
    "cf-browser-verification",
    "challenge-platform",
    "challenges.cloudflare.com",
    "turnstile",
    "ray id",
)


class MachineryTraderScraper(BaseScraper):
    name = "machinerytrader"

    def __init__(
        self,
        url: str,
        interval_seconds: int,
        base_url: str = "https://www.machinerytrader.com",
    ):
        self.url = url
        self.interval_seconds = interval_seconds
        self.base_url = base_url

    async def scrape(self, browser_manager) -> list[dict]:
        page = await browser_manager.get_page(self.name)

        logger.info("Navigating | scraper=%s | url=%s", self.name, self.url)

        response = await page.goto(
            self.url,
            wait_until="domcontentloaded",
        )

        if response:
            logger.info(
                "Navigation response | scraper=%s | status=%s",
                self.name,
                response.status,
            )

        await self._wait_for_real_content(page)

        html = await page.content()

        if self._is_cloudflare_challenge(html):
            raise RuntimeError("Cloudflare challenge still visible after wait")

        listings = self.parse(html)

        if not listings:
            raise RuntimeError("No valid listings parsed")

        return listings

    async def _wait_for_real_content(self, page) -> None:
        # Prefer explicit waits over fixed sleeps.
        # The selector checks for actual listing links.
        try:
            await page.wait_for_selector('a[href*="/listing/"]', timeout=30000)
            return
        except Exception:
            html = await page.content()

            if self._is_cloudflare_challenge(html):
                logger.warning("Cloudflare challenge visible. Waiting for content recovery.")
                try:
                    await page.wait_for_selector('a[href*="/listing/"]', timeout=60000)
                    return
                except Exception:
                    pass

            # Give the parser a chance to validate content before failing.
            return

    def parse(self, html: str) -> list[dict]:
        tree = HTMLParser(html)
        links = tree.css('a[href*="/listing/"]')

        items: list[dict] = []
        seen: set[str] = set()

        for link_node in links:
            href = link_node.attributes.get("href", "").strip()
            url = self._normalize_url(href)

            if not self._is_valid_listing_url(url):
                continue

            if url in seen:
                continue

            title = self._extract_title(link_node)
            if not self._is_valid_title(title):
                continue

            container_text = self._container_text(link_node)
            price = self._extract_price(container_text)

            listing_key = self._listing_key(url)

            item = {
                "listing_key": listing_key,
                "title": title,
                "url": url,
                "price": price,
            }

            seen.add(url)
            items.append(item)

        logger.info("Parsed valid listings | scraper=%s | count=%s", self.name, len(items))
        return items

    def _normalize_url(self, href: str) -> str:
        if not href:
            return ""

        url = urljoin(self.base_url, href)

        parsed = urlparse(url)

        # Remove query/fragment to avoid duplicate keys from tracking params.
        clean = parsed._replace(query="", fragment="")
        return urlunparse(clean)

    def _is_valid_listing_url(self, url: str) -> bool:
        if not url:
            return False

        parsed = urlparse(url)

        if "machinerytrader.com" not in parsed.netloc:
            return False

        if "/listing/" not in parsed.path:
            return False

        # Avoid generic listing/search pages.
        return len(parsed.path.strip("/").split("/")) >= 2

    def _extract_title(self, link_node) -> str:
        text = self._clean_text(link_node.text(separator=" "))

        if len(text) >= 8:
            return text

        # Try nearby parent text when anchor text is too short.
        parent_text = self._container_text(link_node)
        parts = re.split(r"\s{2,}|\|", parent_text)

        for part in parts:
            part = self._clean_text(part)
            if self._is_valid_title(part):
                return part

        return text

    def _container_text(self, node) -> str:
        current = node

        # Walk a few levels up to capture price/title around the listing card.
        for _ in range(5):
            if current.parent is None:
                break
            current = current.parent

            text = self._clean_text(current.text(separator=" "))
            if len(text) > 50:
                return text

        return self._clean_text(node.text(separator=" "))

    def _extract_price(self, text: str) -> str:
        match = re.search(r"(\$\s?[0-9][0-9,]*(?:\.\d{2})?)", text)
        if match:
            return self._clean_text(match.group(1))
        return "N/A"

    def _is_valid_title(self, title: str) -> bool:
        if not title:
            return False

        if len(title) < 8:
            return False

        bad_keywords = {
            "login",
            "sign in",
            "view details",
            "contact us",
            "advertise",
            "privacy",
        }

        lower = title.lower()
        return not any(keyword in lower for keyword in bad_keywords)

    def _listing_key(self, url: str) -> str:
        # Stable and database-safe.
        return hashlib.sha256(url.encode("utf-8")).hexdigest()

    def _clean_text(self, value: str) -> str:
        return re.sub(r"\s+", " ", value or "").strip()

    def _is_cloudflare_challenge(self, html: str) -> bool:
        text = (html or "").lower()
        return any(marker in text for marker in CLOUDFLARE_MARKERS)
