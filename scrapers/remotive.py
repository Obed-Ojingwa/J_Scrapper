"""
scrapers/remotive.py — Remotive.com scraper.

Remotive is a curated remote-job board with clean HTML and no aggressive
bot detection, making it a reliable source.

API note: Remotive also offers a free JSON API:
  https://remotive.com/api/remote-jobs?search=python&limit=100
This scraper uses the API endpoint first and falls back to HTML scraping.
"""

import asyncio
import random
from playwright.async_api import BrowserContext, TimeoutError as PWTimeoutError

import config
from utils.browser import new_page, page_delay
from utils.helpers import async_retry, truncate
from utils.logger import get_logger
from utils.storage import JobListing

log = get_logger(__name__)

SOURCE = "Remotive"
API_URL = "https://remotive.com/api/remote-jobs"


@async_retry(max_tries=config.MAX_RETRIES)
async def scrape_remotive(context: BrowserContext, keyword: str, location: str = "") -> list[JobListing]:
    """
    Scrape Remotive for *keyword*.
    Prefers the JSON API; falls back to HTML parsing.
    Location filtering is post-applied (Remotive is remote-first).
    """
    page = await new_page(context)
    all_jobs: list[JobListing] = []

    try:
        # ── Try JSON API first (much faster and more reliable) ────────────
        api_url = f"{API_URL}?search={keyword}&limit=100"
        log.info("[Remotive] Fetching API: %s", api_url)

        response = await page.goto(api_url, wait_until="networkidle")
        await asyncio.sleep(1)

        try:
            import json
            content = await page.content()
            # The API wraps JSON in <pre> or returns raw JSON
            if "<pre>" in content:
                content = content.split("<pre>")[1].split("</pre>")[0]
            data = json.loads(content)
            jobs_raw = data.get("jobs", [])

            for j in jobs_raw:
                title       = truncate(j.get("title", "N/A"))
                company     = truncate(j.get("company_name", "N/A"))
                loc         = truncate(j.get("candidate_required_location", "Remote"))
                date_str    = j.get("publication_date", "N/A")[:10]  # YYYY-MM-DD
                url         = j.get("url", "")
                desc        = truncate(j.get("description", ""), 300)

                if not url:
                    continue

                all_jobs.append(JobListing(
                    title=title,
                    company=company,
                    location=loc or "Remote",
                    date_posted=date_str,
                    job_url=url,
                    description=desc,
                    source=SOURCE,
                    keyword=keyword,
                ))

            log.info("[Remotive] API returned %d jobs for '%s'", len(all_jobs), keyword)

        except Exception as parse_exc:
            log.warning("[Remotive] API parse failed (%s) — falling back to HTML scraping", parse_exc)
            all_jobs = await _scrape_html(page, keyword)

    except Exception as exc:
        log.error("[Remotive] Error for '%s': %s", keyword, exc)
    finally:
        await page.close()

    return all_jobs


async def _scrape_html(page, keyword: str) -> list[JobListing]:
    """HTML fallback scraper for Remotive."""
    jobs: list[JobListing] = []
    from utils.helpers import build_remotive_url
    url = build_remotive_url(keyword)

    try:
        await page.goto(url, wait_until="domcontentloaded")
        await asyncio.sleep(2)

        cards = await page.query_selector_all("li[data-id], div.job-card")
        log.debug("[Remotive] HTML fallback: %d cards", len(cards))

        for card in cards:
            try:
                title_el   = await card.query_selector("h3, .job-title")
                company_el = await card.query_selector(".company, .company-name")
                loc_el     = await card.query_selector(".location, .job-location")
                date_el    = await card.query_selector("time, .date")
                link_el    = await card.query_selector("a")

                title    = truncate(await title_el.inner_text())   if title_el   else "N/A"
                company  = truncate(await company_el.inner_text()) if company_el else "N/A"
                location = truncate(await loc_el.inner_text())     if loc_el     else "Remote"
                date_str = (await date_el.get_attribute("datetime") or
                            await date_el.inner_text()             if date_el else "N/A")
                href     = await link_el.get_attribute("href")     if link_el    else ""

                if href and not href.startswith("http"):
                    href = "https://remotive.com" + href

                if not href:
                    continue

                jobs.append(JobListing(
                    title=title.strip(),
                    company=company.strip(),
                    location=location.strip(),
                    date_posted=str(date_str).strip(),
                    job_url=href,
                    source=SOURCE,
                    keyword=keyword,
                ))
            except Exception as exc:
                log.debug("[Remotive] Card error: %s", exc)

    except Exception as exc:
        log.error("[Remotive] HTML scrape error: %s", exc)

    return jobs
