"""
utils/browser.py — Playwright browser factory and human-behaviour helpers.

Creates a stealth-configured browser/page, rotates user-agents, and
provides realistic delay / scroll / typing helpers to reduce bot detection.
"""

import asyncio
import random
import time
from typing import Optional

from playwright.async_api import (
    async_playwright,
    Browser,
    BrowserContext,
    Page,
    Playwright,
)

import config
from utils.logger import get_logger

log = get_logger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# User-agent pool — mix of real desktop browser UAs
# ─────────────────────────────────────────────────────────────────────────────
USER_AGENTS: list[str] = [
    # Chrome on Windows
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    # Chrome on macOS
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    # Firefox on Windows
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0",
    # Firefox on Linux
    "Mozilla/5.0 (X11; Linux x86_64; rv:124.0) Gecko/20100101 Firefox/124.0",
    # Edge on Windows
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0",
    # Safari on macOS
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4_1) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4.1 Safari/605.1.15",
]


def random_ua() -> str:
    """Pick a random user-agent string."""
    return random.choice(USER_AGENTS)


# ─────────────────────────────────────────────────────────────────────────────
# Async delay helpers
# ─────────────────────────────────────────────────────────────────────────────

async def random_delay(low: float = 1.0, high: float = 3.0) -> None:
    """Async sleep for a random number of seconds in [low, high]."""
    delay = random.uniform(low, high)
    log.debug("Sleeping %.2fs", delay)
    await asyncio.sleep(delay)


async def page_delay() -> None:
    """Standard inter-page delay from config."""
    await random_delay(*config.DELAY_BETWEEN_PAGES)


async def site_delay() -> None:
    """Standard inter-site delay from config."""
    await random_delay(*config.DELAY_BETWEEN_SITES)


async def keyword_delay() -> None:
    """Standard inter-keyword delay from config."""
    await random_delay(*config.DELAY_BETWEEN_KEYWORDS)


# ─────────────────────────────────────────────────────────────────────────────
# Human-like interactions
# ─────────────────────────────────────────────────────────────────────────────

async def human_scroll(page: Page, steps: int = 5) -> None:
    """Scroll down the page in random increments to simulate reading."""
    for _ in range(steps):
        scroll_y = random.randint(200, 600)
        await page.mouse.wheel(0, scroll_y)
        await random_delay(0.3, 1.0)


async def human_type(page: Page, selector: str, text: str) -> None:
    """Click a field and type text with random inter-keystroke delays."""
    await page.click(selector)
    await random_delay(0.3, 0.7)
    await page.type(selector, text, delay=random.randint(60, 180))


async def dismiss_overlay(page: Page) -> None:
    """Try to close common cookie / sign-in modal overlays."""
    dismiss_selectors = [
        "[aria-label='Dismiss']",
        "button[data-test='modal-close-btn']",
        ".modal__dismiss",
        "#onetrust-accept-btn-handler",
        "button.cookie-accept",
    ]
    for sel in dismiss_selectors:
        try:
            btn = page.locator(sel).first
            if await btn.is_visible(timeout=1500):
                await btn.click()
                log.debug("Dismissed overlay via: %s", sel)
                await random_delay(0.5, 1.5)
                break
        except Exception:
            pass


# ─────────────────────────────────────────────────────────────────────────────
# Browser / context factory
# ─────────────────────────────────────────────────────────────────────────────

async def new_browser(pw: Playwright) -> Browser:
    """Launch a browser with stealth args."""
    launch_kwargs: dict = {
        "headless": config.HEADLESS,
        "args": [
            "--no-sandbox",
            "--disable-blink-features=AutomationControlled",
            "--disable-dev-shm-usage",
            "--disable-gpu",
            "--lang=en-US,en;q=0.9",
        ],
    }
    if config.PROXY:
        launch_kwargs["proxy"] = config.PROXY

    browser_type = getattr(pw, config.BROWSER)   # pw.chromium / pw.firefox / pw.webkit
    browser = await browser_type.launch(**launch_kwargs)
    log.info("Launched %s (headless=%s)", config.BROWSER, config.HEADLESS)
    return browser


async def new_context(browser: Browser, cookies: Optional[list] = None) -> BrowserContext:
    """
    Create a new browser context with a random user-agent,
    realistic viewport, and optional pre-loaded cookies.
    """
    ua = random_ua()
    viewport = {"width": random.randint(1280, 1920), "height": random.randint(768, 1080)}

    ctx_kwargs: dict = {
        "user_agent": ua,
        "viewport": viewport,
        "locale": "en-US",
        "timezone_id": "America/New_York",
        "java_script_enabled": True,
        "bypass_csp": True,
        "extra_http_headers": {
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate, br",
        },
    }
    if config.PROXY:
        ctx_kwargs["proxy"] = config.PROXY

    context = await browser.new_context(**ctx_kwargs)

    # Inject stealth JS to mask navigator.webdriver
    await context.add_init_script("""
        Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
        Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3] });
        Object.defineProperty(navigator, 'languages', { get: () => ['en-US', 'en'] });
        window.chrome = { runtime: {} };
    """)

    if cookies:
        await context.add_cookies(cookies)
        log.debug("Loaded %d cookies into context", len(cookies))

    return context


async def new_page(context: BrowserContext) -> Page:
    """Open a new page and set a realistic navigation timeout."""
    page = await context.new_page()
    page.set_default_navigation_timeout(30_000)
    page.set_default_timeout(15_000)
    return page
