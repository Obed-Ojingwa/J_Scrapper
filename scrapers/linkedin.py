"""
scrapers/linkedin.py — LinkedIn Jobs scraper.

Strategy
--------
1. Try loading saved cookies (linkedin_cookies.json).
2. If cookies are stale / absent → automated login.
3. Search jobs page → paginate up to MAX_PAGES_PER_QUERY.
4. For each card, extract title / company / location / date / URL / snippet.
5. Persist cookies after a successful session.

LinkedIn actively fights scraping. Mitigations used here:
  • Cookie/session reuse (avoids repeated login events)
  • Random delays & human-like scrolling
  • Stealth browser context (see utils/browser.py)
  • Retry decorator for transient failures

If you are blocked repeatedly:
  • Set HEADLESS=False and solve the CAPTCHA manually once to refresh cookies.
  • Rotate IPs/proxies (see PROXY in config.py).
  • Reduce MAX_PAGES_PER_QUERY and increase DELAY_BETWEEN_PAGES.
"""

import asyncio
from playwright.async_api import Page, BrowserContext, TimeoutError as PWTimeoutError

import config
from utils.browser import (
    human_scroll, human_type, page_delay, dismiss_overlay, new_page
)
from utils.helpers import (
    async_retry, build_linkedin_url, check_captcha,
    load_cookies, save_cookies, truncate
)
from utils.logger import get_logger
from utils.storage import JobListing

log = get_logger(__name__)

SOURCE = "LinkedIn"


# ─────────────────────────────────────────────────────────────────────────────
# Login
# ─────────────────────────────────────────────────────────────────────────────

async def _login(page: Page) -> bool:
    """
    Attempt automated LinkedIn login.
    Returns True on success, False on failure.
    """
    log.info("[LinkedIn] Attempting login as %s", config.LINKEDIN_EMAIL)
    try:
        await page.goto("https://www.linkedin.com/login", wait_until="domcontentloaded")
        await asyncio.sleep(2)

        await human_type(page, "#username", config.LINKEDIN_EMAIL)
        await human_type(page, "#password", config.LINKEDIN_PASSWORD)
        await asyncio.sleep(1)
        await page.click("button[type='submit']")

        # Wait for redirect to feed or handle challenge
        await page.wait_for_url("**/feed**", timeout=15_000)
        log.info("[LinkedIn] Login successful.")
        return True

    except PWTimeoutError:
        # May be stuck on CAPTCHA or 2FA page
        url = page.url
        if "challenge" in url or "checkpoint" in url or "captcha" in url:
            log.warning(
                "[LinkedIn] Login challenge detected at %s.\n"
                "  ➜ Set HEADLESS=False, complete the challenge manually,\n"
                "    then cookies will be saved for future runs.", url
            )
            if not config.HEADLESS:
                log.info("[LinkedIn] Waiting 90s for manual challenge completion…")
                await asyncio.sleep(90)
                if "feed" in page.url:
                    return True
        log.error("[LinkedIn] Login failed — page URL: %s", page.url)
        return False

    except Exception as exc:
        log.error("[LinkedIn] Login exception: %s", exc)
        return False


async def _ensure_session(context: BrowserContext, page: Page) -> bool:
    """
    Load cookies or login.  Returns True if we have a valid session.
    """
    # Try cookie-based session first
    cookies = load_cookies(config.LINKEDIN_COOKIES_FILE)
    if cookies:
        await context.add_cookies(cookies)
        await page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded")
        await asyncio.sleep(2)
        if "feed" in page.url or "mynetwork" in page.url:
            log.info("[LinkedIn] Session restored from cookies.")
            return True
        log.info("[LinkedIn] Cookies stale — falling back to login.")

    ok = await _login(page)
    if ok:
        await save_cookies(context, config.LINKEDIN_COOKIES_FILE)
    return ok


# ─────────────────────────────────────────────────────────────────────────────
# Card parsing
# ─────────────────────────────────────────────────────────────────────────────

async def _parse_cards(page: Page, keyword: str) -> list[JobListing]:
    """Extract job listings from the currently visible results page."""
    jobs: list[JobListing] = []

    # Two possible card selectors (LinkedIn A/B tests layouts)
    card_sel = "li.jobs-search-results__list-item, div.job-card-container"
    try:
        await page.wait_for_selector(card_sel, timeout=10_000)
    except PWTimeoutError:
        log.warning("[LinkedIn] No job cards found on page.")
        return jobs

    cards = await page.query_selector_all(card_sel)
    log.debug("[LinkedIn] Found %d cards on page", len(cards))

    for card in cards:
        try:
            title_el    = await card.query_selector("a.job-card-list__title, h3.base-search-card__title")
            company_el  = await card.query_selector("span.job-card-container__company-name, a.hidden-nested-link, h4.base-search-card__subtitle")
            location_el = await card.query_selector("li.job-card-container__metadata-item, span.job-search-card__location")
            date_el     = await card.query_selector("time, span.job-search-card__listdate")
            link_el     = await card.query_selector("a.job-card-list__title, a.base-card__full-link")

            title    = truncate(await title_el.inner_text())    if title_el    else "N/A"
            company  = truncate(await company_el.inner_text())  if company_el  else "N/A"
            location = truncate(await location_el.inner_text()) if location_el else "N/A"
            date_str = (await date_el.get_attribute("datetime") or
                        await date_el.inner_text()              if date_el else "N/A")
            url = await link_el.get_attribute("href") if link_el else ""
            if url and not url.startswith("http"):
                url = "https://www.linkedin.com" + url
            url = url.split("?")[0] if url else ""   # strip tracking params

            if not url:
                continue

            jobs.append(JobListing(
                title=title.strip(),
                company=company.strip(),
                location=location.strip(),
                date_posted=str(date_str).strip(),
                job_url=url,
                description="",   # fetching per-job page is too slow; use snippet if needed
                source=SOURCE,
                keyword=keyword,
            ))
        except Exception as exc:
            log.debug("[LinkedIn] Card parse error: %s", exc)
            continue

    return jobs


# ─────────────────────────────────────────────────────────────────────────────
# Public entry point
# ─────────────────────────────────────────────────────────────────────────────

@async_retry(max_tries=config.MAX_RETRIES)
async def scrape_linkedin(context: BrowserContext, keyword: str, location: str) -> list[JobListing]:
    """
    Scrape LinkedIn Jobs for *keyword* + *location*.
    Returns a flat list of JobListing objects.
    """
    all_jobs: list[JobListing] = []
    page = await new_page(context)

    try:
        # Ensure we have an authenticated session
        ok = await _ensure_session(context, page)
        if not ok:
            log.error("[LinkedIn] No valid session — skipping LinkedIn for keyword '%s'", keyword)
            await page.close()
            return []

        url = build_linkedin_url(keyword, location)
        log.info("[LinkedIn] Searching: %s", url)
        await page.goto(url, wait_until="domcontentloaded")
        await asyncio.sleep(3)
        await dismiss_overlay(page)

        if await check_captcha(page):
            log.warning("[LinkedIn] CAPTCHA on search page — aborting this keyword.")
            await page.close()
            return []

        for page_num in range(1, config.MAX_PAGES_PER_QUERY + 1):
            log.info("[LinkedIn] Page %d for '%s'", page_num, keyword)
            await human_scroll(page, steps=random.randint(4, 8))

            page_jobs = await _parse_cards(page, keyword)
            all_jobs.extend(page_jobs)
            log.info("[LinkedIn] Collected %d jobs (page %d)", len(page_jobs), page_num)

            # Try to go to next page
            next_btn = page.locator("button[aria-label='View next page']").first
            try:
                if not await next_btn.is_visible(timeout=3000):
                    log.info("[LinkedIn] No next-page button — done paginating.")
                    break
                await next_btn.click()
                await page_delay()
                await page.wait_for_load_state("domcontentloaded")
            except Exception:
                log.info("[LinkedIn] Pagination ended for '%s'", keyword)
                break

    except Exception as exc:
        log.error("[LinkedIn] Scrape error for '%s': %s", keyword, exc)
    finally:
        await page.close()

    log.info("[LinkedIn] Total for '%s': %d listings", keyword, len(all_jobs))
    return all_jobs


import random   # noqa: E402  (already imported above but needed in module scope)
