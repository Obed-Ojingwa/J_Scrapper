"""
utils/helpers.py — Shared utilities: retry logic, time-filter parsing,
                   CAPTCHA detection notice, and misc helpers.
"""

import asyncio
import functools
import random
import time
from typing import Any, Callable, TypeVar

import config
from utils.logger import get_logger

log = get_logger(__name__)

F = TypeVar("F", bound=Callable[..., Any])


# ─────────────────────────────────────────────────────────────────────────────
# Retry decorator
# ─────────────────────────────────────────────────────────────────────────────

def async_retry(
    max_tries: int = config.MAX_RETRIES,
    delay: float = config.RETRY_DELAY,
    exceptions: tuple = (Exception,),
) -> Callable[[F], F]:
    """
    Decorator that retries an async function on failure.

    Usage:
        @async_retry(max_tries=3)
        async def fetch_page(page, url): ...
    """
    def decorator(func: F) -> F:
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            last_exc: Exception | None = None
            for attempt in range(1, max_tries + 1):
                try:
                    return await func(*args, **kwargs)
                except exceptions as exc:
                    last_exc = exc
                    wait = delay * attempt + random.uniform(0, 1)
                    log.warning(
                        "[retry %d/%d] %s failed: %s — retrying in %.1fs",
                        attempt, max_tries, func.__name__, exc, wait,
                    )
                    await asyncio.sleep(wait)
            log.error("[retry] %s gave up after %d attempts: %s", func.__name__, max_tries, last_exc)
            raise last_exc  # type: ignore[misc]
        return wrapper  # type: ignore[return-value]
    return decorator


# ─────────────────────────────────────────────────────────────────────────────
# Time-filter helpers
# ─────────────────────────────────────────────────────────────────────────────

# Map LinkedIn's f_TPR parameter values
LINKEDIN_TIME_MAP: dict[str, str] = {
    "24h":   "r86400",
    "week":  "r604800",
    "month": "r2592000",
    "any":   "",
}

# Map Indeed's fromage (age in days) parameter
INDEED_TIME_MAP: dict[str, str] = {
    "24h":   "1",
    "week":  "7",
    "month": "30",
    "any":   "",
}


def linkedin_time_param() -> str:
    return LINKEDIN_TIME_MAP.get(config.TIME_FILTER, "r604800")


def indeed_time_param() -> str:
    return INDEED_TIME_MAP.get(config.TIME_FILTER, "7")


# ─────────────────────────────────────────────────────────────────────────────
# CAPTCHA detection
# ─────────────────────────────────────────────────────────────────────────────

CAPTCHA_SIGNALS: list[str] = [
    "captcha",
    "verify you are human",
    "robot",
    "challenge",
    "security check",
    "please verify",
    "are you a bot",
    "recaptcha",
    "hcaptcha",
]


async def check_captcha(page) -> bool:
    """
    Detect common CAPTCHA indicators on *page*.
    Returns True if a CAPTCHA is suspected.

    ⚠️  Automatic CAPTCHA solving is NOT implemented.
    If detected:
      - Set HEADLESS=False in config.py so you can solve it manually.
      - Consider a CAPTCHA-solving service: 2captcha.com, anti-captcha.com,
        or use undetected-playwright / playwright-stealth for harder targets.
    """
    try:
        content = (await page.content()).lower()
        url = page.url.lower()
        for signal in CAPTCHA_SIGNALS:
            if signal in content or signal in url:
                log.warning("⚠️  CAPTCHA detected on %s — consider manual solve or proxy rotation.", page.url)
                return True
    except Exception:
        pass
    return False


# ─────────────────────────────────────────────────────────────────────────────
# URL builders
# ─────────────────────────────────────────────────────────────────────────────

def build_linkedin_url(keyword: str, location: str) -> str:
    """Construct a LinkedIn Jobs search URL with time and location filters."""
    from urllib.parse import urlencode
    base = "https://www.linkedin.com/jobs/search/?"
    params: dict[str, str] = {
        "keywords": keyword,
        "location": location,
        "f_TPR":    linkedin_time_param(),
        "sortBy":   "DD",   # date descending
    }
    if not params["f_TPR"]:
        del params["f_TPR"]
    return base + urlencode(params)


def build_indeed_url(keyword: str, location: str, start: int = 0) -> str:
    """Construct an Indeed search URL."""
    from urllib.parse import urlencode
    base = "https://www.indeed.com/jobs?"
    params: dict[str, str] = {
        "q":      keyword,
        "l":      location,
        "sort":   "date",
        "start":  str(start),
    }
    age = indeed_time_param()
    if age:
        params["fromage"] = age
    return base + urlencode(params)


def build_remotive_url(keyword: str) -> str:
    from urllib.parse import urlencode
    base = "https://remotive.com/remote-jobs?"
    return base + urlencode({"search": keyword})


def build_wwr_url(keyword: str) -> str:
    from urllib.parse import urlencode
    base = "https://weworkremotely.com/remote-jobs/search?"
    return base + urlencode({"term": keyword})


# ─────────────────────────────────────────────────────────────────────────────
# Cookie persistence helpers (for LinkedIn session)
# ─────────────────────────────────────────────────────────────────────────────

import json as _json


def load_cookies(path: str) -> list[dict]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            cookies = _json.load(f)
            log.info("Loaded %d cookies from %s", len(cookies), path)
            return cookies
    except FileNotFoundError:
        log.debug("Cookie file not found: %s", path)
        return []
    except Exception as e:
        log.warning("Failed to load cookies: %s", e)
        return []


async def save_cookies(context, path: str) -> None:
    try:
        cookies = await context.cookies()
        with open(path, "w", encoding="utf-8") as f:
            _json.dump(cookies, f, indent=2)
        log.info("Saved %d cookies to %s", len(cookies), path)
    except Exception as e:
        log.warning("Failed to save cookies: %s", e)


# ─────────────────────────────────────────────────────────────────────────────
# Misc
# ─────────────────────────────────────────────────────────────────────────────

def truncate(text: str, max_len: int = 300) -> str:
    """Trim *text* to *max_len* characters."""
    return text.strip()[:max_len] if text else ""


# ─────────────────────────────────────────────────────────────────────────────
# Public stub aliases (imported by main.py)
# ─────────────────────────────────────────────────────────────────────────────

from utils.storage import notify_telegram, notify_email, save_to_db

def notify_telegram_stub(jobs):
    notify_telegram(jobs)

def notify_email_stub(jobs):
    notify_email(jobs)

def save_to_db_stub(jobs):
    save_to_db(jobs)
