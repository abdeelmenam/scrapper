# Scraper Control Center

A lightweight production-style scraping control center built with:

- Python
- FastAPI dashboard
- Playwright persistent browser session
- selectolax parser
- SQLite WAL storage
- Async Telegram notifications
- Modular architecture for multiple websites

## Very important

If your Telegram token was hardcoded in old code, rotate it immediately from BotFather.

## Install

```bash
python -m venv venv
```

Windows:

```bash
venv\Scripts\activate
```

Linux / VPS:

```bash
source venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
playwright install chromium
```

Create `.env`:

```bash
copy .env.example .env
```

Linux:

```bash
cp .env.example .env
```

Edit `.env` and set:

```env
TELEGRAM_BOT_TOKEN=your_token
TELEGRAM_CHAT_IDS=1126635005,1150581310
```

## Run

```bash
python run.py
```

Open:

```text
http://localhost:8000
```

## Production / VPS

Use headless mode:

```env
BROWSER_HEADLESS=true
```

Recommended interval:

```env
MACHINERYTRADER_INTERVAL_SECONDS=300
```

## Railway-like deployment notes

This project can run on Railway-like environments, but browser-based scraping may need:

```bash
playwright install --with-deps chromium
```

For very strict bot-protected websites, a normal VPS is usually more stable than serverless/container platforms.

## Add a new scraper

1. Create a new file under:

```text
app/scraping/sites/new_site.py
```

2. Subclass `BaseScraper`.

3. Register it in:

```text
app/main.py
```
