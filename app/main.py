import logging
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.core.config import Settings
from app.core.logging_config import configure_logging
from app.core.runtime_state import RuntimeState
from app.db.sqlite import SQLiteStore
from app.notifications.telegram import TelegramNotifier
from app.scraping.browser import BrowserManager
from app.scraping.engine import ScraperEngine
from app.scraping.sites.machinerytrader import MachineryTraderScraper

load_dotenv()

state = RuntimeState()
settings = Settings.load()
configure_logging(settings.log_level, state)

logger = logging.getLogger(__name__)

store = SQLiteStore(settings.sqlite_db_path)
browser_manager = BrowserManager(settings)
notifier = TelegramNotifier(
    bot_token=settings.telegram_bot_token,
    chat_ids=settings.telegram_chat_ids,
    concurrency=settings.telegram_concurrency,
)


def build_scrapers() -> dict:
    scrapers = {}

    if "machinerytrader" in settings.enabled_scrapers:
        if not settings.machinerytrader_url:
            logger.warning("MACHINERYTRADER_URL is empty. Skipping scraper.")
        else:
            scrapers["machinerytrader"] = MachineryTraderScraper(
                url=settings.machinerytrader_url,
                interval_seconds=settings.machinerytrader_interval_seconds,
            )

    return scrapers


engine = ScraperEngine(
    scrapers=build_scrapers(),
    browser_manager=browser_manager,
    store=store,
    notifier=notifier,
    state=state,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await engine.initialize_statuses()
    await notifier.start()

    logger.info("Application ready. Dashboard started.")

    yield

    logger.info("Application shutdown started.")
    await engine.stop_all()
    await notifier.close()
    await browser_manager.close()
    store.close()


app = FastAPI(title="Scraper Control Center", lifespan=lifespan)

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "dashboard" / "templates"))

app.mount(
    "/static",
    StaticFiles(directory=str(BASE_DIR / "dashboard" / "static")),
    name="static",
)


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "scrapers": list(engine.scrapers.keys()),
        },
    )


@app.get("/api/scrapers")
async def get_scrapers():
    return {
        "scrapers": await state.get_statuses(),
        "recent_errors": store.get_recent_errors(limit=10),
    }


@app.post("/api/scrapers/{scraper_name}/start")
async def start_scraper(scraper_name: str):
    if scraper_name not in engine.scrapers:
        raise HTTPException(status_code=404, detail="Unknown scraper")

    await engine.start(scraper_name)
    return {"ok": True, "message": f"{scraper_name} started"}


@app.post("/api/scrapers/{scraper_name}/stop")
async def stop_scraper(scraper_name: str):
    if scraper_name not in engine.scrapers:
        raise HTTPException(status_code=404, detail="Unknown scraper")

    await engine.stop(scraper_name)
    return {"ok": True, "message": f"{scraper_name} stopped"}


@app.get("/api/logs")
async def get_logs(limit: int = 300):
    return {"logs": await state.get_logs(limit=limit)}


@app.get("/api/health")
async def health():
    statuses = await state.get_statuses()
    has_running = any(item["status"] == "running" for item in statuses)

    return {
        "ok": True,
        "browser_started": browser_manager._context is not None,
        "running_scrapers": has_running,
        "scrapers": statuses,
    }
