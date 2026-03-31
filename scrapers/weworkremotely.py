"""
scrapers/weworkremotely.py — WeWorkRemotely (WWR) scraper.

WWR is a popular remote-only job board with clean HTML and no heavy JS.
It also exposes RSS feeds per category, which this scraper uses as a
primary data source.

RSS feeds (no auth, no bot detection):
  All jobs:         https://weworkremotely.com/remote-jobs.rss
  Programming:      https://weworkremotely.com/categories/remote-programming-jobs.rss
  Design:           https://weworkremotely.com/categories/remote-design-jobs.rss
  ...etc.

This scraper:
  1. Searches the WWR website using the query-param search.
  2. Falls back to the broad RSS feed if the search page fails.
"""

import asyncio
import random
import xml.etree.ElementTree as ET
from playwright.async_api import BrowserContext

import config
from utils.browser import new_page, human_scroll
from utils.helpers import async_retry, build_wwr_url, truncate
from utils.logger import get_logger
from utils.storage import JobListing

log = get_logger(__name__)

SOURCE = "WeWorkRemotely"
RSS_URL = "https://weworkremotely.com/remote-jobs.rss"


@async_retry(max_tries=config.MAX_RETRIES)
async def scrape_weworkremotely(context: BrowserContext, keyword: str, location: str = "") -> list[JobListing]:
    """
    Scrape WeWorkRemotely for *keyword*.
    Tries HTML search first, then RSS feed as fallback.
    """
    page = await new_page(context)
    all_jobs: list[JobListing] = []

    try:
        # ── HTML search ────────────────────────────────────────────────────
        url = build_wwr_url(keyword)
        log.info("[WWR] Searching: %s", url)
        await page.goto(url, wait_until="domcontentloaded")
        await asyncio.sleep(random.uniform(1.5, 3.0))

        jobs = await _parse_html(page, keyword)
        if jobs:
            all_jobs.extend(jobs)
            log.info("[WWR] HTML search: %d jobs for '%s'", len(jobs), keyword)
        else:
            log.info("[WWR] No HTML results — falling back to RSS feed")
            all_jobs = await _parse_rss(page, keyword)

    except Exception as exc:
        log.error("[WWR] Error for '%s': %s", keyword, exc)
    finally:
        await page.close()

    return all_jobs


async def _parse_html(page, keyword: str) -> list[JobListing]:
    """Parse job listings from the WWR search results HTML."""
    jobs: list[JobListing] = []

    card_sel = "li.feature, ul.jobs li"
    try:
        await page.wait_for_selector(card_sel, timeout=8000)
    except Exception:
        return jobs

    cards = await page.query_selector_all(card_sel)
    log.debug("[WWR] %d HTML cards found", len(cards))

    for card in cards:
        try:
            title_el   = await card.query_selector("span.title, h4.title")
            company_el = await card.query_selector("span.company, h3.company")
            loc_el     = await card.query_selector("span.region, span.location")
            date_el    = await card.query_selector("time")
            link_el    = await card.query_selector("a")

            title    = truncate(await title_el.inner_text())   if title_el   else "N/A"
            company  = truncate(await company_el.inner_text()) if company_el else "N/A"
            location = truncate(await loc_el.inner_text())     if loc_el     else "Remote"
            date_str = (await date_el.get_attribute("datetime") or
                        await date_el.inner_text()             if date_el else "N/A")
            href     = await link_el.get_attribute("href")     if link_el    else ""

            if href and not href.startswith("http"):
                href = "https://weworkremotely.com" + href
            if not href:
                continue

            jobs.append(JobListing(
                title=title.strip(),
                company=company.strip(),
                location=location.strip() or "Remote",
                date_posted=str(date_str).strip(),
                job_url=href,
                source=SOURCE,
                keyword=keyword,
            ))
        except Exception as exc:
            log.debug("[WWR] Card parse error: %s", exc)

    return jobs


async def _parse_rss(page, keyword: str) -> list[JobListing]:
    """
    Fetch and parse the WWR all-jobs RSS feed, filtering by keyword.
    RSS is very reliable and doesn't require JS rendering.
    """
    jobs: list[JobListing] = []
    kw_lower = keyword.lower()

    try:
        log.info("[WWR] Fetching RSS: %s", RSS_URL)
        await page.goto(RSS_URL, wait_until="networkidle")
        xml_content = await page.content()

        # Strip HTML wrapper if present
        if "<pre>" in xml_content:
            xml_content = xml_content.split("<pre>")[1].split("</pre>")[0]
        if "<?xml" not in xml_content and "<rss" not in xml_content:
            xml_content = xml_content.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")

        root = ET.fromstring(xml_content)
        ns = {"dc": "http://purl.org/dc/elements/1.1/"}

        for item in root.iter("item"):
            title_el    = item.find("title")
            company_el  = item.find("dc:creator", ns)
            pubdate_el  = item.find("pubDate")
            link_el     = item.find("link")
            desc_el     = item.find("description")

            title   = (title_el.text   or "").strip()
            company = (company_el.text  or "N/A").strip() if company_el is not None else "N/A"
            date_str= (pubdate_el.text  or "N/A").strip() if pubdate_el is not None else "N/A"
            url     = (link_el.text     or "").strip()     if link_el   is not None else ""
            desc    = truncate((desc_el.text or "").strip(), 300) if desc_el is not None else ""

            # Filter by keyword (title or description match)
            if kw_lower and kw_lower not in title.lower() and kw_lower not in desc.lower():
                continue

            if not url:
                continue

            jobs.append(JobListing(
                title=title,
                company=company,
                location="Remote",
                date_posted=date_str,
                job_url=url,
                description=desc,
                source=SOURCE,
                keyword=keyword,
            ))

        log.info("[WWR] RSS yielded %d matching jobs for '%s'", len(jobs), keyword)

    except Exception as exc:
        log.error("[WWR] RSS parse error: %s", exc)

    return jobs
