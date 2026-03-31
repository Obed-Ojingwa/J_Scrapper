"""
utils/storage.py — JobListing dataclass, deduplication, and multi-format export.

Handles:
  • Canonical job record schema
  • In-memory deduplication by URL hash
  • Saving to CSV / JSON / Excel
  • Remote-only post-filter
  • Future DB / notification hooks (stubbed)
"""

import csv
import hashlib
import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Optional

import config
from utils.logger import get_logger

log = get_logger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# Data model
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class JobListing:
    """
    Canonical representation of a single job listing.
    All scraper modules must return lists of JobListing objects.
    """
    title:       str
    company:     str
    location:    str
    date_posted: str           # raw string from source (e.g. "2 days ago")
    job_url:     str
    description: str = ""      # short snippet / first 300 chars — optional
    source:      str = ""      # e.g. "LinkedIn", "Indeed"
    keyword:     str = ""      # the search keyword that produced this result
    scraped_at:  str = field(
        default_factory=lambda: datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")
    )

    @property
    def uid(self) -> str:
        """SHA-256 of the normalised URL — used for deduplication."""
        url = self.job_url.strip().lower().split("?")[0]  # drop query params
        return hashlib.sha256(url.encode()).hexdigest()

    def is_remote(self) -> bool:
        """Heuristic check for remote listings."""
        remote_kw = {"remote", "work from home", "wfh", "anywhere", "distributed"}
        haystack = f"{self.title} {self.location} {self.description}".lower()
        return any(k in haystack for k in remote_kw)


# ─────────────────────────────────────────────────────────────────────────────
# Deduplication registry
# ─────────────────────────────────────────────────────────────────────────────

class JobRegistry:
    """Thread-safe(ish) in-memory deduplicated job store."""

    def __init__(self) -> None:
        self._seen: set[str] = set()
        self._jobs: list[JobListing] = []

    def add(self, job: JobListing) -> bool:
        """Add *job* if not already seen. Returns True if newly added."""
        uid = job.uid
        if uid in self._seen:
            log.debug("Duplicate skipped: %s", job.job_url)
            return False
        self._seen.add(uid)
        self._jobs.append(job)
        return True

    def add_many(self, jobs: list[JobListing]) -> int:
        """Bulk-add. Returns count of newly added listings."""
        return sum(1 for j in jobs if self.add(j))

    def all_jobs(self) -> list[JobListing]:
        return list(self._jobs)

    def filter_remote(self) -> list[JobListing]:
        return [j for j in self._jobs if j.is_remote()]

    def __len__(self) -> int:
        return len(self._jobs)


# ─────────────────────────────────────────────────────────────────────────────
# Output helpers
# ─────────────────────────────────────────────────────────────────────────────

FIELDS = [
    "title", "company", "location", "date_posted",
    "job_url", "description", "source", "keyword", "scraped_at",
]


def _ensure_output_dir() -> str:
    os.makedirs(config.OUTPUT_DIR, exist_ok=True)
    return config.OUTPUT_DIR


def save_csv(jobs: list[JobListing]) -> str:
    out_dir = _ensure_output_dir()
    path = os.path.join(out_dir, config.OUTPUT_CSV)
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        for j in jobs:
            row = asdict(j)
            writer.writerow({k: row.get(k, "") for k in FIELDS})
    log.info("CSV saved → %s (%d rows)", path, len(jobs))
    return path


def save_json(jobs: list[JobListing]) -> str:
    out_dir = _ensure_output_dir()
    path = os.path.join(out_dir, config.OUTPUT_JSON)
    data = [asdict(j) for j in jobs]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    log.info("JSON saved → %s (%d records)", path, len(jobs))
    return path


def save_excel(jobs: list[JobListing]) -> str:
    """
    Save jobs to an Excel workbook with auto-column widths.
    Requires openpyxl (listed in requirements.txt).
    """
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment
        from openpyxl.utils import get_column_letter
    except ImportError:
        log.warning("openpyxl not installed — skipping Excel export")
        return ""

    out_dir = _ensure_output_dir()
    path = os.path.join(out_dir, config.OUTPUT_XLSX)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Jobs"

    # Header row
    header_fill = PatternFill("solid", fgColor="1F4E79")
    header_font = Font(color="FFFFFF", bold=True)
    headers = [f.replace("_", " ").title() for f in FIELDS]
    ws.append(headers)
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    # Data rows
    for j in jobs:
        row_dict = asdict(j)
        ws.append([row_dict.get(f, "") for f in FIELDS])

    # Auto-width
    for col_idx, col_cells in enumerate(ws.columns, start=1):
        max_len = max((len(str(c.value or "")) for c in col_cells), default=10)
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max_len + 4, 60)

    wb.save(path)
    log.info("Excel saved → %s (%d rows)", path, len(jobs))
    return path


def save_all(registry: JobRegistry) -> None:
    """Write CSV + JSON + Excel for the jobs in *registry*."""
    jobs = registry.all_jobs()
    if config.REMOTE_ONLY:
        jobs = registry.filter_remote()
        log.info("Remote-only filter applied: %d/%d jobs kept", len(jobs), len(registry))

    if not jobs:
        log.warning("No jobs to save.")
        return

    save_csv(jobs)
    save_json(jobs)
    save_excel(jobs)
    log.info("All outputs written. Total unique listings: %d", len(jobs))


# ─────────────────────────────────────────────────────────────────────────────
# Future integration stubs
# ─────────────────────────────────────────────────────────────────────────────

def notify_telegram(jobs: list[JobListing]) -> None:
    """
    FUTURE: Send new job alerts via a Telegram bot.

    To activate:
      1. Set TELEGRAM_ENABLED = True in config.py
      2. Provide TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID (env vars or .env)
      3. pip install python-telegram-bot
      4. Uncomment and implement the body below.

    Example skeleton:
        import telegram
        bot = telegram.Bot(token=config.TELEGRAM_BOT_TOKEN)
        for job in jobs[:10]:  # cap to avoid flooding
            msg = f"*{job.title}* @ {job.company}\\n{job.location}\\n{job.job_url}"
            bot.send_message(chat_id=config.TELEGRAM_CHAT_ID, text=msg, parse_mode="Markdown")
    """
    if not config.TELEGRAM_ENABLED:
        return
    log.info("[Telegram] Would send %d job alerts (stub).", len(jobs))


def notify_email(jobs: list[JobListing]) -> None:
    """
    FUTURE: Send new job alerts via SMTP email.

    To activate:
      1. Set EMAIL_ENABLED = True in config.py
      2. Set EMAIL_USER / EMAIL_PASSWORD (env vars or .env)
      3. Uncomment and implement the body below.

    Example skeleton:
        import smtplib
        from email.mime.text import MIMEText
        body = "\\n".join(f"{j.title} @ {j.company}: {j.job_url}" for j in jobs[:20])
        msg = MIMEText(body)
        msg["Subject"] = f"Job Scraper: {len(jobs)} new listings"
        msg["From"] = config.EMAIL_USER
        msg["To"] = ", ".join(config.EMAIL_RECIPIENTS)
        with smtplib.SMTP(config.EMAIL_SMTP_HOST, config.EMAIL_SMTP_PORT) as s:
            s.starttls()
            s.login(config.EMAIL_USER, config.EMAIL_PASSWORD)
            s.send_message(msg)
    """
    if not config.EMAIL_ENABLED:
        return
    log.info("[Email] Would send %d job alerts (stub).", len(jobs))


def save_to_db(jobs: list[JobListing]) -> None:
    """
    FUTURE: Persist jobs to SQLite or PostgreSQL.

    SQLite example:
        import sqlite3
        con = sqlite3.connect(config.DB_SQLITE_PATH)
        con.execute('''CREATE TABLE IF NOT EXISTS jobs (
            uid TEXT PRIMARY KEY, title TEXT, company TEXT, location TEXT,
            date_posted TEXT, job_url TEXT, description TEXT, source TEXT,
            keyword TEXT, scraped_at TEXT)''')
        con.executemany("INSERT OR IGNORE INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?)",
            [(j.uid, j.title, j.company, j.location, j.date_posted,
              j.job_url, j.description, j.source, j.keyword, j.scraped_at) for j in jobs])
        con.commit()

    PostgreSQL example (asyncpg or psycopg2):
        import psycopg2
        conn = psycopg2.connect(config.DB_PG_DSN)
        ...
    """
    if not config.DB_ENABLED:
        return
    log.info("[DB] Would persist %d jobs (stub).", len(jobs))


# ─────────────────────────────────────────────────────────────────────────────
# Public stub aliases (imported by main.py)
# ─────────────────────────────────────────────────────────────────────────────

def notify_telegram_stub(jobs: list) -> None:
    notify_telegram(jobs)

def notify_email_stub(jobs: list) -> None:
    notify_email(jobs)

def save_to_db_stub(jobs: list) -> None:
    save_to_db(jobs)
