# 🔍 Job Scraper System

A robust, production-ready multi-source job scraper built with Python and Playwright.
Scrapes LinkedIn, Indeed, Remotive, and WeWorkRemotely — with modular support for more.

---

## 📁 Project Structure

```
job_scraper/
├── main.py                   # Orchestrator + CLI entry point
├── config.py                 # ← ALL user settings live here
├── requirements.txt
├── .env.example              # Template for secrets
│
├── scrapers/
│   ├── __init__.py
│   ├── linkedin.py           # LinkedIn scraper (cookie/session-based)
│   ├── indeed.py             # Indeed scraper
│   ├── remotive.py           # Remotive scraper (API + HTML fallback)
│   ├── weworkremotely.py     # WWR scraper (HTML + RSS fallback)
│   └── glassdoor.py          # Glassdoor scraper (disabled by default)
│
├── utils/
│   ├── __init__.py
│   ├── browser.py            # Playwright browser factory + human helpers
│   ├── helpers.py            # Retry logic, URL builders, cookie helpers
│   ├── logger.py             # Rotating file + console logger
│   └── storage.py            # JobListing model, dedup, CSV/JSON/Excel export
│
├── output/                   # ← Generated output files land here
│   ├── jobs.csv
│   ├── jobs.json
│   └── jobs.xlsx
│
└── logs/
    └── scraper.log           # Rotating log file
```

---

## ⚙️ Setup Instructions

### 1. Prerequisites

| Requirement | Minimum Version |
|---|---|
| Python | 3.10+ |
| pip | latest |
| Git (optional) | any |

Works on **Ubuntu / Xubuntu**, **Debian**, **macOS**, and **Windows 10/11**.

---

### 2. Clone / Download

```bash
# If using git
git clone https://github.com/yourname/job-scraper.git
cd job-scraper

# Or just unzip the downloaded folder and cd into it
cd job_scraper
```

---

### 3. Create a Virtual Environment

**Linux / macOS:**
```bash
python3 -m venv venv
source venv/bin/activate
```

**Windows (PowerShell):**
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

---

### 4. Install Python Dependencies

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

---

### 5. Install Playwright Browsers

```bash
# Install only Chromium (recommended — smallest download)
playwright install chromium

# Or install all browsers
playwright install

# On Linux you may also need system dependencies:
playwright install-deps chromium
```

---

### 6. Configure Secrets (LinkedIn + optional integrations)

Copy the example env file and fill in your credentials:

```bash
cp .env.example .env
```

Edit `.env`:
```dotenv
# LinkedIn (required if SOURCES["linkedin"] = True)
LINKEDIN_EMAIL=your_email@example.com
LINKEDIN_PASSWORD=your_linkedin_password

# Telegram (optional)
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=

# Email SMTP (optional)
EMAIL_USER=
EMAIL_PASSWORD=

# PostgreSQL (optional)
DATABASE_URL=postgresql://user:password@localhost:5432/jobs
```

> **Never commit `.env` to version control.** It's already in `.gitignore`.

---

### 7. Customise `config.py`

Open `config.py` and edit the clearly marked sections:

```python
# === CHANGE KEYWORDS HERE ===
KEYWORDS = [
    "Python Developer",
    "Android Kotlin Developer",
]

# === CHANGE LOCATION HERE ===
LOCATION = "Remote"

# Time filter
TIME_FILTER = "week"   # "24h" | "week" | "month" | "any"

# Remote-only post-filter
REMOTE_ONLY = True

# Toggle sources
SOURCES = {
    "linkedin":       True,
    "indeed":         True,
    "remotive":       True,
    "weworkremotely": True,
    "glassdoor":      False,  # disabled by default
}
```

---

## 🚀 How to Run

### Basic run (uses config.py defaults)
```bash
python main.py
```

### Override keywords and location via CLI
```bash
python main.py --keywords "Python Developer" "Django Engineer" --location "Remote"
```

### Visible browser (useful for debugging or solving CAPTCHAs)
```bash
python main.py --no-headless
```

### Filter to remote jobs only
```bash
python main.py --remote-only
```

### Only scrape specific sources
```bash
python main.py --sources linkedin indeed
```

### Set time filter
```bash
python main.py --time-filter 24h
```

### Run continuously every 60 minutes
```bash
python main.py --interval 60
```

### Full example
```bash
python main.py \
  --keywords "Machine Learning Engineer" "Data Scientist" \
  --location "United States" \
  --sources linkedin indeed remotive \
  --time-filter week \
  --remote-only \
  --interval 120
```

### Show all CLI options
```bash
python main.py --help
```

---

## 📦 Output Files

After a successful run, the `output/` directory will contain:

| File | Description |
|---|---|
| `jobs.csv` | Comma-separated, opens in Excel / LibreOffice |
| `jobs.json` | Machine-readable, suitable for downstream processing |
| `jobs.xlsx` | Formatted Excel workbook with auto-column widths |

### Job record fields

| Field | Example |
|---|---|
| `title` | Senior Python Developer |
| `company` | Acme Corp |
| `location` | Remote (USA) |
| `date_posted` | 2024-05-10 or "2 days ago" |
| `job_url` | https://linkedin.com/jobs/view/... |
| `description` | First 300 chars of job snippet |
| `source` | LinkedIn / Indeed / Remotive / WeWorkRemotely |
| `keyword` | Python Developer |
| `scraped_at` | 2024-05-12 14:33:01 UTC |

---

## 🔐 LinkedIn Strategy

LinkedIn is the hardest source to scrape reliably. The system uses:

1. **Cookie persistence** — After the first successful login, cookies are saved to
   `linkedin_cookies.json`. All subsequent runs reuse the session without logging in again.

2. **Automated login fallback** — If cookies expire, the scraper logs in automatically
   using your credentials from `.env`.

3. **Challenge detection** — If LinkedIn serves a CAPTCHA or 2FA page, the scraper
   logs a warning. Set `HEADLESS = False` in `config.py` to see the browser and complete
   the challenge manually. Cookies are then saved for future runs.

4. **Gentle rate limiting** — Random delays and human-like scrolling reduce detection risk.

### Refreshing LinkedIn cookies manually

```bash
# Run with visible browser, log in, solve any challenge
python main.py --no-headless --sources linkedin --keywords "test"
# Cookies are auto-saved to linkedin_cookies.json after successful login
```

---

## 🛡️ Anti-Blocking Strategy

| Technique | Implementation |
|---|---|
| Random user-agent rotation | 7 real desktop browser UAs in `utils/browser.py` |
| Randomised delays | `DELAY_BETWEEN_PAGES`, `DELAY_BETWEEN_SITES` in `config.py` |
| Human-like scrolling | `human_scroll()` in `utils/browser.py` |
| Human-like typing | `human_type()` — random keystroke delays |
| Overlay/modal dismissal | `dismiss_overlay()` closes cookie banners automatically |
| webdriver property masking | `navigator.webdriver` set to `undefined` via init script |
| Per-source fresh context | Each source gets a new browser context (fresh fingerprint) |
| CAPTCHA detection | `check_captcha()` warns and skips rather than hanging |
| Retry with backoff | `@async_retry` decorator on every scraper function |
| Cookie session reuse | LinkedIn session persisted across runs |

### Proxy support

To add proxies, edit `config.py`:

```python
PROXY = {
    "server":   "http://proxy.example.com:8080",
    "username": "user",
    "password": "pass",
}
```

Recommended proxy providers for scraping:
- **Bright Data** (residential rotating proxies — most reliable)
- **Oxylabs**
- **Smartproxy**
- **ProxyMesh**

---

## 🔄 Scheduling (Production)

### Built-in scheduler (simple)
```bash
python main.py --interval 60
```

### Cron job (Linux — runs at 8am and 6pm daily)
```bash
crontab -e
# Add:
0 8,18 * * * /path/to/venv/bin/python /path/to/job_scraper/main.py >> /path/to/logs/cron.log 2>&1
```

### Windows Task Scheduler
1. Open Task Scheduler → Create Basic Task
2. Set trigger: Daily / Hourly
3. Action: Start a program → `python.exe` with arguments `main.py`

### systemd service (Linux — runs as a daemon)
```ini
# /etc/systemd/system/job-scraper.service
[Unit]
Description=Job Scraper Service

[Service]
ExecStart=/path/to/venv/bin/python /path/to/job_scraper/main.py --interval 60
WorkingDirectory=/path/to/job_scraper
Restart=always
User=youruser

[Install]
WantedBy=multi-user.target
```
```bash
sudo systemctl enable job-scraper
sudo systemctl start job-scraper
```

---

## 🔔 Future Integrations

### Telegram Bot Alerts

1. Create a bot via [@BotFather](https://t.me/botfather) — get a token.
2. Get your chat ID from [@userinfobot](https://t.me/userinfobot).
3. Set in `.env`:
   ```
   TELEGRAM_BOT_TOKEN=your_token
   TELEGRAM_CHAT_ID=your_chat_id
   ```
4. In `config.py`: `TELEGRAM_ENABLED = True`
5. Install: `pip install python-telegram-bot`
6. Implement the body in `utils/storage.py` → `notify_telegram()`:
   ```python
   import telegram
   bot = telegram.Bot(token=config.TELEGRAM_BOT_TOKEN)
   for job in jobs[:10]:
       msg = f"*{job.title}* @ {job.company}\n{job.location}\n{job.job_url}"
       bot.send_message(chat_id=config.TELEGRAM_CHAT_ID, text=msg, parse_mode="Markdown")
   ```

---

### Email Notifications

1. Set in `.env`: `EMAIL_USER`, `EMAIL_PASSWORD`
2. In `config.py`: `EMAIL_ENABLED = True`, set `EMAIL_RECIPIENTS`
3. Uses Python's built-in `smtplib` — no extra install.
4. Implement the body in `utils/storage.py` → `notify_email()`.

For Gmail: enable "App Passwords" in your Google Account security settings
and use the app password as `EMAIL_PASSWORD`.

---

### Database Storage

#### SQLite (zero config)
```python
# config.py
DB_ENABLED = True
DB_TYPE = "sqlite"
DB_SQLITE_PATH = "jobs.db"
```
Implement the body in `utils/storage.py` → `save_to_db()`.

Schema (auto-created):
```sql
CREATE TABLE IF NOT EXISTS jobs (
    uid TEXT PRIMARY KEY,
    title TEXT, company TEXT, location TEXT,
    date_posted TEXT, job_url TEXT, description TEXT,
    source TEXT, keyword TEXT, scraped_at TEXT
);
```

#### PostgreSQL
```python
# config.py
DB_ENABLED = True
DB_TYPE = "postgresql"
# Set DATABASE_URL in .env
```
Install: `pip install psycopg2-binary`

---

## 📈 Scaling Suggestions

### Current system
Good for: personal use, small teams, up to ~500 jobs/run, single machine.

---

### Level 2 — Scrapy migration
When you need: faster crawling, built-in middleware pipeline, distributed support.

```bash
pip install scrapy
scrapy startproject job_scraper_scrapy
```
- Port each `scrapers/*.py` module to a Scrapy Spider.
- Use `scrapy-playwright` for JS-rendered pages.
- Use `scrapy-rotating-proxies` for IP rotation.
- Store via `scrapy-jsonexporter` or a pipeline to PostgreSQL.

---

### Level 3 — Official APIs (most reliable)
Avoid scraping entirely where possible:

| Source | API |
|---|---|
| Indeed | [Indeed Publisher API](https://developer.indeed.com/) |
| LinkedIn | [LinkedIn Jobs API](https://developer.linkedin.com/product-catalog/jobs) (partner access) |
| Remotive | [Remotive JSON API](https://remotive.com/api/remote-jobs) (free, no auth) |
| Adzuna | [Adzuna API](https://developer.adzuna.com/) (free tier available) |
| The Muse | [The Muse API](https://www.themuse.com/developers) (free) |

---

### Level 4 — Cloud / Distributed
For large-scale scraping (thousands of jobs/day):

- **Containerise**: Dockerise the scraper, run with `docker-compose`.
- **Orchestrate**: Use **Celery** + **Redis** for task queuing.
- **Browser farms**: **Browserless.io**, **Apify**, or **Playwright on AWS Lambda**.
- **Proxy rotation**: **Bright Data Proxy Manager** or **Oxylabs Super Proxy**.
- **Storage**: PostgreSQL + **pgvector** for semantic job matching.
- **Dashboard**: **Grafana** + **PostgreSQL** to visualise scraping health.

```
User → FastAPI → Celery Task Queue → Scraper Workers (N) → PostgreSQL
                        ↓
                  Redis (broker)
                        ↓
              Telegram / Email alerts
```

---

## 🐛 Troubleshooting

| Problem | Fix |
|---|---|
| `playwright install` fails | Run `playwright install-deps chromium` (Linux) |
| LinkedIn CAPTCHA | Set `HEADLESS=False`, solve manually, cookies auto-save |
| Indeed blocks after a few pages | Increase `DELAY_BETWEEN_PAGES` in `config.py` |
| `No job cards found` | Site layout changed — open browser (`--no-headless`) and inspect selectors |
| Empty output | Check `logs/scraper.log` for errors |
| `ImportError: No module named playwright` | Activate venv: `source venv/bin/activate` |
| Cookie file stale | Delete `linkedin_cookies.json` and re-run |
| `TimeoutError` on navigation | Increase `page.set_default_navigation_timeout` in `utils/browser.py` |

---

## 📋 Logging

Logs go to both the console and `logs/scraper.log` (rotating, 5MB × 3 files).

Change log verbosity in `config.py`:
```python
LOG_LEVEL = "DEBUG"   # "DEBUG" | "INFO" | "WARNING" | "ERROR"
```

---

## 📄 License

MIT — use freely, modify as needed.
