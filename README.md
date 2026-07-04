# Meaco aircon restock watcher

Watches [meaco.com air conditioners](https://www.meaco.com/collections/air-conditioners)
and messages you the moment any unit changes from **out of stock → in stock**.

It reads Meaco's Shopify `products.json` feed (reliable structured data, not
HTML scraping), and only alerts on a *transition* into stock, so you never get
spammed while an item stays available.

Notification channels: **Telegram** (easiest, free) and/or **email**.

---

## Quick start (run locally)

No dependencies — just Python 3.9+.

```bash
python3 check_stock.py --report   # print current stock table and exit
python3 check_stock.py            # check once, alert on new restocks
python3 check_stock.py --watch --interval 900   # loop, check every 15 min
```

With no notification channel configured, a detected restock is printed to the
terminal. To actually get pinged, set up Telegram (below).

---

## Set up Telegram alerts (≈2 minutes)

1. In Telegram, message **@BotFather**, send `/newbot`, follow the prompts.
   It gives you a **bot token** like `123456789:AAE...`.
2. Send your new bot any message (say "hi") so it's allowed to message you.
3. Get your **chat id**: open
   `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates` in a browser and copy
   the number in `"chat":{"id": ...}`.
4. Run with the two values set:

```bash
export TELEGRAM_BOT_TOKEN="123456789:AAE..."
export TELEGRAM_CHAT_ID="987654321"
python3 check_stock.py
```

Test it end-to-end without waiting for a real restock:

```bash
rm -f state.json                       # forget previous state
echo '{}' > /dev/null                  # (state now empty)
# temporarily flip an item to "in stock" to prove the alert path:
python3 - <<'PY'
import check_stock as c
c.notify([{ "title":"TEST — Meaco Cirro 12000", "price":"519.99",
            "url":"https://www.meaco.com/collections/air-conditioners"}])
PY
```

## Optional: email alerts

Set these instead of (or in addition to) the Telegram vars. For Gmail you must
use an **App Password** (Google Account → Security → App passwords), not your
normal password.

```bash
export SMTP_HOST="smtp.gmail.com"
export SMTP_PORT="587"
export SMTP_USER="d1001sm3@gmail.com"
export SMTP_PASS="your-16-char-app-password"
export EMAIL_TO="d1001sm3@gmail.com"
```

---

## Free 24/7 hosting with GitHub Actions (recommended)

Your PC doesn't need to be on. GitHub runs the check every 15 minutes for free.

1. Create a **private** GitHub repo and push these files:
   ```bash
   git init && git add . && git commit -m "Meaco restock watcher"
   git branch -M main
   git remote add origin git@github.com:<you>/meaco-reminder.git
   git push -u origin main
   ```
2. In the repo: **Settings → Secrets and variables → Actions → New repository
   secret**, add:
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
   - (optional email) `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `EMAIL_TO`
3. Go to the **Actions** tab, enable workflows, and hit **Run workflow** on
   "Meaco stock check" to test. After that it runs automatically every 15 min.

The workflow commits `state.json` back to the repo after each run — that's how
it remembers what was already in stock. `[skip ci]` in the commit message stops
those commits from triggering extra runs.

> Note: GitHub's free scheduled runs can be delayed a few minutes under load,
> and are paused if a repo has no activity for 60 days (a manual run re-enables
> them). For this use case that's fine.

### Prefer AWS?
You can instead run `check_stock.py` on an EC2 `t4g.nano` via cron, or as a
Lambda on an EventBridge 15-min schedule (store `state.json` in S3 by pointing
`STATE_FILE` at a mounted path or adapting `load_state`/`save_state`). GitHub
Actions is simpler and free, so start there.

---

## Files

| File | Purpose |
|------|---------|
| `check_stock.py` | The watcher. Stdlib only. |
| `.github/workflows/stock-check.yml` | Free scheduled hosting on GitHub Actions. |
| `state.json` | Auto-created; remembers last-known availability. |
