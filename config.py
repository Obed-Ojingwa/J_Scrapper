"""
config.py — Central configuration for the Job Scraper System.

All user-facing settings live here. Edit this file to customise
what gets scraped, where, and how results are saved.
"""

# ─────────────────────────────────────────────────────────────────────────────
# === CHANGE KEYWORDS HERE ===
# Add or remove job-search keywords. Each entry is scraped independently.
# ─────────────────────────────────────────────────────────────────────────────
KEYWORDS: list[str] = [
    "Python Developer",
    "Android Kotlin Developer",
    # "Data Engineer",
    # "Machine Learning Engineer",
    # "Django Developer",
]

# ─────────────────────────────────────────────────────────────────────────────
# === CHANGE LOCATION HERE ===
# Examples: "Remote", "United States", "London", "Lagos, Nigeria", ""
# Leave as "" to skip location filtering.
# ─────────────────────────────────────────────────────────────────────────────
LOCATION: str = "Remote"

# ─────────────────────────────────────────────────────────────────────────────
# === REMOTE-ONLY FILTER ===
# If True, post-filters results to keep only listings that mention "remote"
# in their title, location, or description (case-insensitive).
# ─────────────────────────────────────────────────────────────────────────────
REMOTE_ONLY: bool = True

# ─────────────────────────────────────────────────────────────────────────────
# === TIME FILTER ===
# How recently a job must have been posted to be included.
# Options: "24h", "week", "month", "any"
# ─────────────────────────────────────────────────────────────────────────────
TIME_FILTER: str = "week"   # "24h" | "week" | "month" | "any"

# ─────────────────────────────────────────────────────────────────────────────
# === SOURCES TO SCRAPE ===
# Enable / disable individual scrapers.
# ─────────────────────────────────────────────────────────────────────────────
SOURCES: dict[str, bool] = {
    "linkedin":     True,
    "indeed":       True,
    "remotive":     True,   # remotive.com — clean remote-job board, no JS wall
    "weworkremotely": True, # weworkremotely.com — reliable RSS-backed scraper
    "glassdoor":    False,  # Glassdoor is heavily JS-gated; keep False unless proxies ready
}

# ─────────────────────────────────────────────────────────────────────────────
# === BROWSER SETTINGS ===
# ─────────────────────────────────────────────────────────────────────────────
HEADLESS: bool = True           # False → visible browser window (good for debugging)
BROWSER: str   = "chromium"     # "chromium" | "firefox" | "webkit"  (Playwright engines)

# ─────────────────────────────────────────────────────────────────────────────
# === DELAYS & RATE LIMITING ===
# All values in seconds. Ranges produce a uniform random delay.
# ─────────────────────────────────────────────────────────────────────────────
DELAY_BETWEEN_PAGES  = (2.5, 6.0)   # (min, max) pause between pagination clicks
DELAY_BETWEEN_SITES  = (5.0, 12.0)  # pause between switching to a new source
DELAY_BETWEEN_KEYWORDS = (3.0, 8.0) # pause between keyword searches on same site
MAX_PAGES_PER_QUERY  = 5            # maximum pagination depth per keyword/site

# ─────────────────────────────────────────────────────────────────────────────
# === RETRY LOGIC ===
# ─────────────────────────────────────────────────────────────────────────────
MAX_RETRIES: int  = 3
RETRY_DELAY: float = 4.0   # seconds to wait before a retry

# ─────────────────────────────────────────────────────────────────────────────
# === LINKEDIN CREDENTIALS ===
# Used only if SOURCES["linkedin"] is True.
# Store real creds in a .env file and load with python-dotenv (see README).
# NEVER commit real passwords to version control.
# ─────────────────────────────────────────────────────────────────────────────
import os
LINKEDIN_EMAIL:    str = os.getenv("LINKEDIN_EMAIL",    "your_email@example.com")
LINKEDIN_PASSWORD: str = os.getenv("LINKEDIN_PASSWORD", "your_password")
LINKEDIN_COOKIES_FILE: str = "linkedin_cookies.json"   # persisted session

# ─────────────────────────────────────────────────────────────────────────────
# === PROXY SETTINGS ===
# Leave SERVER as None to disable proxies.
# Future integration: plug in a rotating proxy provider URL here.
# ─────────────────────────────────────────────────────────────────────────────
PROXY: dict | None = None
# PROXY = {
#     "server":   "http://proxy.example.com:8080",
#     "username": "proxy_user",
#     "password": "proxy_pass",
# }

# ─────────────────────────────────────────────────────────────────────────────
# === OUTPUT ===
# ─────────────────────────────────────────────────────────────────────────────
OUTPUT_DIR:  str = "output"
OUTPUT_CSV:  str = "jobs.csv"
OUTPUT_JSON: str = "jobs.json"
OUTPUT_XLSX: str = "jobs.xlsx"

# ─────────────────────────────────────────────────────────────────────────────
# === LOGGING ===
# ─────────────────────────────────────────────────────────────────────────────
LOG_DIR:   str = "logs"
LOG_FILE:  str = "scraper.log"
LOG_LEVEL: str = "INFO"   # "DEBUG" | "INFO" | "WARNING" | "ERROR"

# ─────────────────────────────────────────────────────────────────────────────
# === CONTINUOUS / SCHEDULED RUN ===
# Set SCHEDULE_INTERVAL_MINUTES > 0 to run on a loop.
# 0 means run once and exit.
# ─────────────────────────────────────────────────────────────────────────────
SCHEDULE_INTERVAL_MINUTES: int = 0   # e.g. 60 → re-scrape every hour

# ─────────────────────────────────────────────────────────────────────────────
# === FUTURE INTEGRATIONS (placeholders) ===
# ─────────────────────────────────────────────────────────────────────────────

# --- Telegram bot ---
TELEGRAM_ENABLED:  bool = False
TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID:   str = os.getenv("TELEGRAM_CHAT_ID",   "")

# --- Email notifications ---
EMAIL_ENABLED:    bool = False
EMAIL_SMTP_HOST:  str  = os.getenv("EMAIL_SMTP_HOST",  "smtp.gmail.com")
EMAIL_SMTP_PORT:  int  = int(os.getenv("EMAIL_SMTP_PORT", "587"))
EMAIL_USER:       str  = os.getenv("EMAIL_USER",  "you@gmail.com")
EMAIL_PASSWORD:   str  = os.getenv("EMAIL_PASSWORD", "")
EMAIL_RECIPIENTS: list[str] = ["recipient@example.com"]

# --- Database ---
DB_ENABLED: bool = False
DB_TYPE:    str  = "sqlite"         # "sqlite" | "postgresql"
DB_SQLITE_PATH: str = "jobs.db"
DB_PG_DSN:  str  = os.getenv(
    "DATABASE_URL",
    "postgresql://user:password@localhost:5432/jobs"
)
