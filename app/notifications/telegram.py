import asyncio
import logging
from datetime import datetime, timezone

import aiohttp

logger = logging.getLogger(__name__)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class TelegramNotifier:
    def __init__(
        self,
        bot_token: str,
        chat_ids: list[str],
        concurrency: int = 4,
    ):
        self.bot_token = bot_token
        self.chat_ids = chat_ids
        self.concurrency = max(1, concurrency)
        self._session: aiohttp.ClientSession | None = None
        self.last_success_time: str | None = None

    @property
    def enabled(self) -> bool:
        return bool(self.bot_token and self.chat_ids)

    async def start(self) -> None:
        if self._session is None:
            timeout = aiohttp.ClientTimeout(total=30)
            self._session = aiohttp.ClientSession(timeout=timeout)

    async def close(self) -> None:
        if self._session:
            await self._session.close()
            self._session = None

    async def send_many(self, messages: list[str]) -> int:
        if not messages:
            return 0

        if not self.enabled:
            logger.warning("Telegram disabled. Missing token or chat IDs.")
            return 0

        await self.start()

        semaphore = asyncio.Semaphore(self.concurrency)
        tasks = []

        for message in messages:
            for chat_id in self.chat_ids:
                tasks.append(
                    self._send_one_with_semaphore(
                        semaphore=semaphore,
                        chat_id=chat_id,
                        text=message,
                    )
                )

        results = await asyncio.gather(*tasks, return_exceptions=True)
        success_count = sum(1 for result in results if result is True)

        if success_count:
            self.last_success_time = utc_now_iso()

        return success_count

    async def _send_one_with_semaphore(
        self,
        semaphore: asyncio.Semaphore,
        chat_id: str,
        text: str,
    ) -> bool:
        async with semaphore:
            return await self._send_one(chat_id=chat_id, text=text)

    async def _send_one(self, chat_id: str, text: str) -> bool:
        assert self._session is not None

        url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"

        try:
            async with self._session.post(
                url,
                data={
                    "chat_id": chat_id,
                    "text": text[:4000],
                    "disable_web_page_preview": "false",
                },
            ) as response:
                body = await response.text()

                if response.status == 429:
                    retry_after = 5
                    try:
                        payload = await response.json()
                        retry_after = int(
                            payload.get("parameters", {}).get("retry_after", 5)
                        )
                    except Exception:
                        pass

                    logger.warning(
                        "Telegram rate limited | chat_id=%s | retry_after=%s",
                        chat_id,
                        retry_after,
                    )
                    await asyncio.sleep(retry_after)
                    return await self._send_one(chat_id=chat_id, text=text)

                if response.status >= 400:
                    logger.error(
                        "Telegram failed | chat_id=%s | status=%s | body=%s",
                        chat_id,
                        response.status,
                        body[:500],
                    )
                    return False

                logger.info("Telegram sent | chat_id=%s", chat_id)
                return True

        except Exception as error:
            logger.exception("Telegram exception | chat_id=%s | error=%s", chat_id, error)
            return False
