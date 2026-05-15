from abc import ABC, abstractmethod


class BaseScraper(ABC):
    name: str
    interval_seconds: int

    @abstractmethod
    async def scrape(self, browser_manager) -> list[dict]:
        """Return normalized listings.

        Required listing keys:
        - listing_key
        - title
        - url
        - price
        """

    def build_message(self, item: dict) -> str:
        return (
            f"NEW LISTING\n\n"
            f"Source: {self.name}\n"
            f"Title: {item.get('title', 'N/A')}\n"
            f"Price: {item.get('price', 'N/A')}\n"
            f"Link: {item.get('url', '')}"
        )
