# Facebook Marketplace Search Bot

A Python + Playwright scraper for Facebook Marketplace with price and whole-word keyword filtering.

## Setup in VSCodium

1. Open this folder in VSCodium (`File > Open Folder...`).
2. Open the integrated terminal (`Ctrl + ~` or `Terminal > New Terminal`).
3. Create and activate a virtual environment:
   ```bash
   python -m venv .venv
   # Windows:
   .venv\Scripts\activate
   # macOS / Linux:
   source .venv/bin/activate
   ```
4. Install dependencies and Chromium:
   ```bash
   pip install -r requirements.txt
   playwright install chromium
   ```
5. Edit `config.json` with your city, search query, price range, and keywords.
6. Press `F5` in VSCodium to run and debug `fb_bot.py`.
