"""
scrapers/indeed.py — Indeed Jobs scraper.

Indeed is more scraping-friendly than LinkedIn but still uses bot detection.
Strategy:
  • Build search URL with keyword, location, date, and pagination offset.
  • Parse job cards from the DOM.
  • Use retry + human-like behaviour.
  • Pagination: Indeed uses ?start=0, 10, 20 … (10 results per page).

Note: Indeed blocks some regions and uses Cloudflare on their API endpoints.
If you hit repeated blocks, try rotating proxies or use the Indeed Publisher API
(requires approval): https://developer.indeed.com/
"""

import asyncio
import random
from playwright.async_api import Page, BrowserContext, TimeoutError as PWTimeoutError

import config
from utils.browser import human_scroll, page_delay, dismiss_overlay, new_page
from utils.helpers import async_retry, build_indeed_url, check_captcha, truncate
from utils.logger import get_logger
from utils.storage import JobListing

log = get_logger(__name__)

SOURCE = "Indeed"


async def _parse_cards(page: Page, keyword: str) -> list[JobListing]:
    """Extract job listings from the current Indeed results page."""
    jobs: list[JobListing] = []

    # Indeed wraps cards in <div class="job_seen_beacon"> or <li class="css-...">
    card_selectors = [
        "div.job_seen_beacon",
        "div[data-testid='slider_item']",
        "li.css-5lfssm",
    ]

    cards = []
    for sel in card_selectors:
        cards = await page.query_selector_all(sel)
        if cards:
            log.debug("[Indeed] Found %d cards with selector '%s'", len(cards), sel)
            break

    if not cards:
        log.warning("[Indeed] No job cards found — page may be blocked or layout changed.")
        return jobs

    for card in cards:
        try:
            # Title
            title_el   = await card.query_selector("h2.jobTitle > a, h2 a[data-jk], a[id^='job_']")
            company_el = await card.query_selector("span.companyName, [data-testid='company-name']")
            loc_el     = await card.query_selector("div.companyLocation, [data-testid='text-location']")
            date_el    = await card.query_selector("span.date, [data-testid='myJobsStateDate']")
            desc_el    = await card.query_selector("div.job-snippet, [data-testid='jobsnippet']")

            title    = truncate(await title_el.inner_text())    if title_el    else "N/A"
            company  = truncate(await company_el.inner_text())  if company_el  else "N/A"
            location = truncate(await loc_el.inner_text())      if loc_el      else "N/A"
            date_str = truncate(await date_el.inner_text())     if date_el     else "N/A"
            desc     = truncate(await desc_el.inner_text(), 300)if desc_el     else ""

            # Build job URL
            href = await title_el.get_attribute("href") if title_el else None
            if href:
                url = "https://www.indeed.com" + href if href.startswith("/") else href
                url = url.split("vjk=")[0]  # strip tracking tail
            else:
                jk = await card.get_attribute("data-jk") or ""
                url = f"https://www.indeed.com/viewjob?jk={jk}" if jk else ""

            if not url:
                continue

            jobs.append(JobListing(
                title=title.strip(),
                company=company.strip(),
                location=location.strip(),
                date_posted=date_str.strip(),
                job_url=url,
                description=desc.strip(),
                source=SOURCE,
                keyword=keyword,
            ))
        except Exception as exc:
            log.debug("[Indeed] Card parse error: %s", exc)

    return jobs


@async_retry(max_tries=config.MAX_RETRIES)
async def scrape_indeed(context: BrowserContext, keyword: str, location: str) -> list[JobListing]:
    """
    Scrape Indeed for *keyword* + *location*.
    Paginates up to MAX_PAGES_PER_QUERY × 10 results per page.
    """
    all_jobs: list[JobListing] = []
    page = await new_page(context)

    try:
        for page_num in range(config.MAX_PAGES_PER_QUERY):
            start = page_num * 10
            url = build_indeed_url(keyword, location, start=start)
            log.info("[Indeed] Page %d | start=%d | %s", page_num + 1, start, url)

            await page.goto(url, wait_until="domcontentloaded")
            await asyncio.sleep(random.uniform(2, 4))
            await dismiss_overlay(page)

            if await check_captcha(page):
                log.warning("[Indeed] CAPTCHA detected — pausing Indeed scrape.")
                break

            page_jobs = await _parse_cards(page, keyword)
            if not page_jobs:
                log.info("[Indeed] Empty page — done paginating.")
                break

            all_jobs.extend(page_jobs)
            log.info("[Indeed] Page %d: %d jobs collected", page_num + 1, len(page_jobs))

            await human_scroll(page, steps=random.randint(3, 6))
            await page_delay()

    except Exception as exc:
        log.error("[Indeed] Scrape error for '%s': %s", keyword, exc)
    finally:
        await page.close()

    log.info("[Indeed] Total for '%s': %d listings", keyword, len(all_jobs))
    return all_jobs
