#!/usr/bin/env python3
"""Meaco air-conditioner restock watcher.

Checks the Meaco air-conditioner collection and notifies you (Telegram and/or
email) when a product changes from out-of-stock to in-stock.

Uses only the Python standard library, so there is nothing to `pip install`.

Modes:
  --report            Print a stock table and exit (no notifications).
  (default / --once)  Check once, notify on any new restocks, update state.
  --watch             Loop forever, checking every --interval seconds.

Notification channels are enabled by setting environment variables:

  Telegram:  TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
  Email:     SMTP_HOST, SMTP_PORT (default 587), SMTP_USER, SMTP_PASS,
             EMAIL_TO (defaults to SMTP_USER), EMAIL_FROM (defaults to SMTP_USER)

See README.md for setup.
"""

import argparse
import json
import os
import smtplib
import sys
import time
from email.message import EmailMessage
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

COLLECTION_URL = "https://www.meaco.com/collections/air-conditioners/products.json"
STATE_FILE = Path(os.environ.get("STATE_FILE", "state.json"))
USER_AGENT = "meaco-restock-watcher/1.0 (+https://github.com/)"


def load_dotenv(path=".env"):
    """Load KEY=value lines from a .env file into the environment.

    Stdlib only — no python-dotenv needed. Existing environment variables win
    (so real env vars / GitHub secrets always override the file), and lines
    that are blank, comments (#), or missing '=' are ignored. Optional
    surrounding quotes and a leading `export ` are stripped.
    """
    p = Path(path)
    if not p.exists():
        return
    for raw in p.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):]
        key, _, val = line.partition("=")
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


# --------------------------------------------------------------------------- #
# Fetching stock
# --------------------------------------------------------------------------- #
def fetch_products():
    """Return the list of products from the Shopify products.json endpoint.

    Shopify paginates at up to 250 products per page; we page until empty.
    """
    products = []
    page = 1
    while True:
        url = f"{COLLECTION_URL}?limit=250&page={page}"
        req = Request(url, headers={"User-Agent": USER_AGENT})
        with urlopen(req, timeout=30) as resp:
            data = json.load(resp)
        batch = data.get("products", [])
        if not batch:
            break
        products.extend(batch)
        if len(batch) < 250:
            break
        page += 1
    return products


def read_stock():
    """Return {handle: {title, price, available, url}} for every product."""
    stock = {}
    for p in fetch_products():
        variants = p.get("variants", [])
        available = any(v.get("available") for v in variants)
        price = variants[0].get("price", "?") if variants else "?"
        handle = p["handle"]
        stock[handle] = {
            "title": p["title"],
            "price": price,
            "available": available,
            "url": f"https://www.meaco.com/products/{handle}",
        }
    return stock


# --------------------------------------------------------------------------- #
# State (so we only alert on out-of-stock -> in-stock transitions)
# --------------------------------------------------------------------------- #
def load_state():
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text())
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def save_state(stock):
    # Persist just the availability flag per handle; that's all we compare on.
    flags = {h: info["available"] for h, info in stock.items()}
    STATE_FILE.write_text(json.dumps(flags, indent=2, sort_keys=True))


def new_restocks(stock, previous):
    """Handles that are available now but were not available last time.

    A handle we've never seen before counts as a restock only if it's in
    stock right now (so the first run doesn't stay silent on a live restock,
    but also doesn't fire for items that were already out of stock).
    """
    restocked = []
    for handle, info in stock.items():
        if info["available"] and not previous.get(handle, False):
            restocked.append(info)
    return restocked


# --------------------------------------------------------------------------- #
# Notifications
# --------------------------------------------------------------------------- #
def send_telegram(text):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return False
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = json.dumps(
        {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
    ).encode()
    req = Request(url, data=payload, headers={"Content-Type": "application/json"})
    try:
        with urlopen(req, timeout=30) as resp:
            resp.read()
        return True
    except (HTTPError, URLError) as e:
        print(f"[telegram] failed: {e}", file=sys.stderr)
        return False


def send_email(subject, body):
    host = os.environ.get("SMTP_HOST")
    user = os.environ.get("SMTP_USER")
    password = os.environ.get("SMTP_PASS")
    if not host or not user or not password:
        return False
    port = int(os.environ.get("SMTP_PORT", "587"))
    to_addr = os.environ.get("EMAIL_TO", user)
    from_addr = os.environ.get("EMAIL_FROM", user)

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = to_addr
    msg.set_content(body)
    try:
        with smtplib.SMTP(host, port, timeout=30) as server:
            server.starttls()
            server.login(user, password)
            server.send_message(msg)
        return True
    except (smtplib.SMTPException, OSError) as e:
        print(f"[email] failed: {e}", file=sys.stderr)
        return False


def notify(restocked):
    lines_html = ["\U0001f7e2 <b>Meaco aircon back in stock!</b>", ""]
    lines_plain = ["Meaco aircon back in stock!", ""]
    for info in restocked:
        lines_html.append(f"• <a href=\"{info['url']}\">{info['title']}</a> — £{info['price']}")
        lines_plain.append(f"* {info['title']} — £{info['price']}\n  {info['url']}")

    html = "\n".join(lines_html)
    plain = "\n".join(lines_plain)

    sent_any = False
    if send_telegram(html):
        print("[notify] Telegram sent")
        sent_any = True
    if send_email("Meaco aircon back in stock!", plain):
        print("[notify] Email sent")
        sent_any = True
    if not sent_any:
        print(
            "[notify] No channel configured (set TELEGRAM_* or SMTP_* env vars). "
            "Restock detected:\n" + plain,
            file=sys.stderr,
        )


# --------------------------------------------------------------------------- #
# Output
# --------------------------------------------------------------------------- #
def print_report(stock):
    if not stock:
        print("No products found.")
        return
    width = max(len(i["title"]) for i in stock.values())
    for info in sorted(stock.values(), key=lambda i: i["title"]):
        status = "IN STOCK" if info["available"] else "out of stock"
        mark = "✅" if info["available"] else "❌"
        print(f"{mark} {info['title']:<{width}}  £{info['price']:>7}  {status}")


def run_once(quiet=False):
    stock = read_stock()
    previous = load_state()
    restocked = new_restocks(stock, previous)
    if restocked:
        notify(restocked)
    elif not quiet:
        in_stock = sum(1 for i in stock.values() if i["available"])
        print(f"[{now()}] Checked {len(stock)} products, {in_stock} in stock, no new restocks.")
    save_state(stock)
    return restocked


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def main():
    parser = argparse.ArgumentParser(description="Meaco air-conditioner restock watcher.")
    parser.add_argument("--report", action="store_true", help="Print stock table and exit.")
    parser.add_argument("--once", action="store_true", help="Check once (default).")
    parser.add_argument("--watch", action="store_true", help="Loop forever, checking periodically.")
    parser.add_argument("--interval", type=int, default=900, help="Seconds between --watch checks (default 900).")
    parser.add_argument("--test", action="store_true", help="Send a test notification and exit.")
    args = parser.parse_args()

    load_dotenv()  # pull TELEGRAM_*/SMTP_* from a local .env if present

    if args.test:
        notify([{
            "title": "TEST — Meaco watcher is working",
            "price": "0.00",
            "url": "https://www.meaco.com/collections/air-conditioners",
        }])
        return

    if args.report:
        print_report(read_stock())
        return

    if args.watch:
        print(f"[{now()}] Watching every {args.interval}s. Ctrl-C to stop.")
        while True:
            try:
                run_once()
            except (HTTPError, URLError) as e:
                print(f"[{now()}] fetch error: {e}", file=sys.stderr)
            time.sleep(args.interval)
    else:
        run_once()


if __name__ == "__main__":
    main()
