import json
import os
import re
import smtplib
import time
import urllib.parse
from email.message import EmailMessage
from playwright.sync_api import sync_playwright

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.getenv("DATA_DIR", BASE_DIR)
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
COOKIES_PATH = os.path.join(DATA_DIR, "fb_cookies.json")
SEEN_PATH = os.path.join(DATA_DIR, "seen_listings.json")


def load_config() -> dict:
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def load_seen() -> set[str]:
    if not os.path.exists(SEEN_PATH):
        return set()
    with open(SEEN_PATH, "r", encoding="utf-8") as f:
        return set(json.load(f))


def save_seen(seen: set[str]) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(SEEN_PATH, "w", encoding="utf-8") as f:
        json.dump(sorted(seen), f, indent=2)


def load_cookies(cookies_path: str) -> list[dict]:
    with open(cookies_path, "r", encoding="utf-8") as f:
        raw_cookies = json.load(f)

    cleaned = []
    for c in raw_cookies:
        cookie = {
            "name": c["name"],
            "value": c["value"],
            "domain": c["domain"],
            "path": c.get("path", "/"),
            "httpOnly": bool(c.get("httpOnly", False)),
            "secure": bool(c.get("secure", True)),
        }
        same_site = str(c.get("sameSite", "")).capitalize()
        cookie["sameSite"] = same_site if same_site in ("Strict", "Lax", "None") else "Lax"

        if c.get("expirationDate"):
            cookie["expires"] = float(c["expirationDate"])
        elif c.get("expires"):
            cookie["expires"] = float(c["expires"])

        cleaned.append(cookie)
    return cleaned


def matches_keywords(title: str, must_include: list[str], exclude: list[str]) -> bool:
    title_lower = title.lower()
    for kw in must_include:
        if not re.search(rf"\b{re.escape(kw.lower())}\b", title_lower):
            return False
    for bad_kw in exclude:
        if re.search(rf"\b{re.escape(bad_kw.lower())}\b", title_lower):
            return False
    return True


def send_email_alert(new_items: list[dict], cfg: dict) -> None:
    smtp_host = os.getenv("SMTP_HOST", cfg.get("smtp_host", ""))
    smtp_port = int(os.getenv("SMTP_PORT", cfg.get("smtp_port", 587)))
    smtp_user = os.getenv("SMTP_USER", cfg.get("smtp_user", ""))
    smtp_pass = os.getenv("SMTP_PASS", cfg.get("smtp_pass", ""))
    smtp_from = os.getenv("SMTP_FROM", cfg.get("smtp_from", "")) or smtp_user
    alert_to = os.getenv("ALERT_TO", cfg.get("alert_to", ""))

    if not all([smtp_host, smtp_user, smtp_pass, smtp_from, alert_to]):
        print("SMTP settings incomplete; skipping email alert.")
        return

    msg = EmailMessage()
    msg["Subject"] = f"FB Marketplace: {len(new_items)} new match(es) for '{cfg['query']}'"
    msg["From"] = smtp_from
    msg["To"] = alert_to

    lines = [f"New Facebook Marketplace listings matching '{cfg['query']}' in {cfg['city']}:\n"]
    for item in new_items:
        lines.append(f"{item['price']} | {item['title']} ({item['location']})\n{item['url']}\n")
    msg.set_content("\n".join(lines))

    with smtplib.SMTP(smtp_host, smtp_port) as server:
        server.starttls()
        server.login(smtp_user, smtp_pass)
        server.send_message(msg)
    print(f"Sent email alert for {len(new_items)} new listing(s).")

def search_marketplace(cfg: dict) -> list[dict]:
    params = {"query": cfg["query"]}
    if cfg.get("min_price") is not None:
        params["minPrice"] = cfg["min_price"]
    if cfg.get("max_price") is not None:
        params["maxPrice"] = cfg["max_price"]
    if cfg.get("newest_first", False):
        params["sortBy"] = "creation_time_descend"

    url = f"https://www.facebook.com/marketplace/{cfg['city']}/search/?{urllib.parse.urlencode(params)}"

    if not os.path.exists(COOKIES_PATH):
        raise FileNotFoundError(f"Missing {COOKIES_PATH}. Upload your exported fb_cookies.json.")

    with sync_playwright() as p:
        launch_args = [
            "--disable-blink-features=AutomationControlled",
            "--disable-dev-shm-usage",
            "--no-sandbox",
            "--disable-ipv6",
            "--disable-gpu",
        ]
        proxy_server = os.getenv("PROXY_SERVER", cfg.get("proxy_server", ""))
        proxy = {"server": proxy_server} if proxy_server else None

        browser = p.chromium.launch(
            headless=cfg.get("headless", True),
            args=launch_args,
            proxy=proxy,
        )
        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        )
        context.add_cookies(load_cookies(COOKIES_PATH))

        page = context.new_page()
        page.set_default_timeout(60000)

        for attempt in range(3):
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                break
            except Exception as e:
                if attempt == 2:
                    browser.close()
                    raise
                print(f"Navigation attempt {attempt + 1} failed ({e}); retrying in 5s...")
                time.sleep(5)

        time.sleep(4)

        if "login" in page.url:
            browser.close()
            raise RuntimeError("Facebook redirected to login. Refresh fb_cookies.json from your PC.")

        page.wait_for_selector('a[href*="/marketplace/item/"]', timeout=60000)
        page.mouse.wheel(0, 2000)
        time.sleep(3)

        listings = page.eval_on_selector_all(
            'a[href*="/marketplace/item/"]',
            r"""elements => elements.map(el => ({
                text: el.innerText.split('\n'),
                link: el.href.split('?')[0]
            }))""",
        )

        seen_page = set()
        results = []
        for item in listings:
            link = item["link"]
            if link in seen_page or len(item["text"]) < 2:
                continue
            seen_page.add(link)

            price, title = item["text"][0], item["text"][1]
            location = item["text"][2] if len(item["text"]) > 2 else "N/A"

            if matches_keywords(title, cfg.get("must_include", []), cfg.get("exclude", [])):
                results.append(
                    {
                        "price": price,
                        "title": title,
                        "location": location,
                        "url": link,
                    }
                )

        browser.close()
        return results


if __name__ == "__main__":
    cfg = load_config()
    seen = load_seen()
    matches = search_marketplace(cfg)

    new_items = [item for item in matches if item["url"] not in seen]
    for item in new_items:
        seen.add(item["url"])

    save_seen(seen)

    print(f"Total matched: {len(matches)} | New: {len(new_items)}")
    for item in new_items:
        print(f"{item['price']} | {item['title']} ({item['location']})\n   {item['url']}")

    if new_items:
        send_email_alert(new_items, cfg)