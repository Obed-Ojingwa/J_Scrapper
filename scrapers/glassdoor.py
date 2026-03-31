"""
scrapers/glassdoor.py — Glassdoor Jobs scraper (optional / fallback).

⚠️  Glassdoor is among the most aggressively bot-protected job boards.
    It uses Cloudflare, require login for full listings, and frequently
    serves CAPTCHAs to headless browsers.

    This scraper is provided as a best-effort implementation.
    Expect lower reliability without:
      • Rotating residential proxies
      • Playwright-stealth / FingerprintJS bypass
      • Valid Glassdoor session cookies

    Enable in config.py: SOURCES["glassdoor"] = True
    It is disabled by default.
"""

import asyncio
import random
from urllib.parse import urlencode

from playwright.async_api import BrowserContext, TimeoutError as PWTimeoutError

import config
from utils.browser import human_scroll, page_delay, dismiss_overlay, new_page
from utils.helpers import async_retry, check_captcha, truncate
from utils.logger import get_logger
from utils.storage import JobListing

log = get_logger(__name__)

SOURCE = "Glassdoor"


def _build_glassdoor_url(keyword: str, location: str) -> str:
    base = "https://www.glassdoor.com/Job/jobs.htm?"
    params = {
        "sc.keyword": keyword,
        "locT":       "N",
        "locId":      0,
        "jobType":    "",
        "fromAge":    _time_param(),
        "minSalary":  0,
        "includeNoSalaryJobs": "true",
        "radius":     100,
        "cityId":     -1,
        "minRating":  0.0,
        "industryId": 0,
        "sgocId":     0,
        "seniorityType": "all",
        "typedKeyword": keyword,
        "context":    "Jobs",
        "dropdown":   0,
    }
    if location:
        params["locKeyword"] = location
    return base + urlencode(params)


def _time_param() -> str:
    mapping = {"24h": "1", "week": "7", "month": "30", "any": ""}
    return mapping.get(config.TIME_FILTER, "7")


async def _parse_cards(page, keyword: str) -> list[JobListing]:
    jobs: list[JobListing] = []

    selectors = [
        "li[data-test='jobListing']",
        "article.JobCard_jobCardContainer__company_rating__TlNP",
        "div[data-test='jobCard']",
        "li.react-job-listing",
    ]

    cards = []
    for sel in selectors:
        cards = await page.query_selector_all(sel)
        if cards:
            break

    if not cards:
        log.warning("[Glassdoor] No job cards found — may be blocked or layout changed.")
        return jobs

    for card in cards:
        try:
            title_el   = await card.query_selector("[data-test='job-title'], a.jobLink, h3")
            company_el = await card.query_selector("[data-test='employer-name'], span.employer-name")
            loc_el     = await card.query_selector("[data-test='emp-location'], span.loc")
            date_el    = await card.query_selector("[data-test='job-age'], span.job-age")
            link_el    = await card.query_selector("a")

            title    = truncate(await title_el.inner_text())   if title_el   else "N/A"
            company  = truncate(await company_el.inner_text()) if company_el else "N/A"
            location = truncate(await loc_el.inner_text())     if loc_el     else "N/A"
            date_str = truncate(await date_el.inner_text())    if date_el    else "N/A"
            href     = await link_el.get_attribute("href")     if link_el    else ""

            if href and not href.startswith("http"):
                href = "https://www.glassdoor.com" + href

            if not href:
                continue

            jobs.append(JobListing(
                title=title.strip(),
                company=company.strip(),
                location=location.strip(),
                date_posted=date_str.strip(),
                job_url=href,
                source=SOURCE,
                keyword=keyword,
            ))
        except Exception as exc:
            log.debug("[Glassdoor] Card error: %s", exc)

    return jobs


@async_retry(max_tries=config.MAX_RETRIES)
async def scrape_glassdoor(context: BrowserContext, keyword: str, location: str) -> list[JobListing]:
    """
    Scrape Glassdoor for *keyword* + *location*.
    Disabled by default — see module docstring for caveats.
    """
    all_jobs: list[JobListing] = []
    page = await new_page(context)

    try:
        url = _build_glassdoor_url(keyword, location)
        log.info("[Glassdoor] Searching: %s", url)
        await page.goto(url, wait_until="domcontentloaded")
        await asyncio.sleep(random.uniform(3, 6))
        await dismiss_overlay(page)

        if await check_captcha(page):
            log.warning("[Glassdoor] CAPTCHA detected — skipping Glassdoor for '%s'", keyword)
            return []

        for page_num in range(1, config.MAX_PAGES_PER_QUERY + 1):
            log.info("[Glassdoor] Page %d for '%s'", page_num, keyword)
            await human_scroll(page, steps=random.randint(4, 7))

            page_jobs = await _parse_cards(page, keyword)
            all_jobs.extend(page_jobs)

            if not page_jobs:
                break

            # Glassdoor pagination: click "Show more jobs" or numbered pages
            next_btn = page.locator("button[data-test='pagination-next']").first
            try:
                if not await next_btn.is_visible(timeout=3000):
                    break
                await next_btn.click()
                await page_delay()
            except Exception:
                break

    except Exception as exc:
        log.error("[Glassdoor] Scrape error for '%s': %s", keyword, exc)
    finally:
        await page.close()

    log.info("[Glassdoor] Total for '%s': %d listings", keyword, len(all_jobs))
    return all_jobs
