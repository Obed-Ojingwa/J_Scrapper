"""
main.py — Job Scraper Orchestrator

Entry point for the job-scraping system. Handles:
  • CLI argument parsing (keyword, location, source flags, headless toggle, etc.)
  • Browser lifecycle management (single browser, per-keyword context)
  • Sequential scraping across all enabled sources and keywords
  • Result deduplication and multi-format output
  • Scheduled re-runs (via --interval)

Quick start:
  python main.py
  python main.py --keywords "Python Developer" --location "Remote"
  python main.py --keywords "ML Engineer" "Data Scientist" --no-headless
  python main.py --interval 60   # run every 60 minutes

Full usage: python main.py --help
"""

import utils.clients
import utils.http_session
import utils.transport
import utils.session
import argparse
import asyncio
import sys
import time

from playwright.async_api import async_playwright

import config
from utils.browser import new_browser, new_context, site_delay, keyword_delay
from utils.logger import get_logger
from utils.storage import JobRegistry, save_all, notify_telegram, notify_email, save_to_db

log = get_logger(__name__)


# ─────────────────────────────────────────────────────────────────────────────
# Scraper dispatch map
# ─────────────────────────────────────────────────────────────────────────────

async def _get_scraper_map():
    """Lazy-import scrapers to avoid loading Playwright until needed."""
    from scrapers.linkedin        import scrape_linkedin
    from scrapers.indeed          import scrape_indeed
    from scrapers.remotive        import scrape_remotive
    from scrapers.weworkremotely  import scrape_weworkremotely
    from scrapers.glassdoor       import scrape_glassdoor

    return {
        "linkedin":       scrape_linkedin,
        "indeed":         scrape_indeed,
        "remotive":       scrape_remotive,
        "weworkremotely": scrape_weworkremotely,
        "glassdoor":      scrape_glassdoor,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Core scraping routine
# ─────────────────────────────────────────────────────────────────────────────

async def run_scrape(keywords: list[str], location: str) -> JobRegistry:
    """
    Run all enabled scrapers for every keyword.
    Returns a populated JobRegistry.
    """
    registry = JobRegistry()
    scraper_map = await _get_scraper_map()

    # Determine which sources to run
    active_sources = [src for src, enabled in config.SOURCES.items() if enabled]
    if not active_sources:
        log.error("No sources enabled in config.py — exiting.")
        return registry

    log.info("=" * 60)
    log.info("Job Scraper starting")
    log.info("Keywords : %s", keywords)
    log.info("Location : %s", location)
    log.info("Sources  : %s", active_sources)
    log.info("=" * 60)

    async with async_playwright() as pw:
        browser = await new_browser(pw)

        for keyword in keywords:
            log.info("──── Keyword: '%s' ────", keyword)

            for source in active_sources:
                scrape_fn = scraper_map.get(source)
                if scrape_fn is None:
                    log.warning("No scraper registered for source '%s'", source)
                    continue

                log.info("[%s] Starting scrape for '%s'…", source.capitalize(), keyword)

                # Each source gets its own browser context (fresh fingerprint)
                context = await new_context(browser)

                try:
                    jobs = await scrape_fn(context, keyword, location)
                    added = registry.add_many(jobs)
                    log.info(
                        "[%s] '%s' → %d found, %d new (total unique: %d)",
                        source.capitalize(), keyword, len(jobs), added, len(registry)
                    )
                except Exception as exc:
                    log.error("[%s] Unexpected error for '%s': %s", source, keyword, exc)
                finally:
                    await context.close()
                    await site_delay()

            await keyword_delay()

        await browser.close()

    log.info("Scraping complete. %d unique listings collected.", len(registry))
    return registry


# ─────────────────────────────────────────────────────────────────────────────
# Single-run wrapper
# ─────────────────────────────────────────────────────────────────────────────

def run_once(keywords: list[str], location: str) -> None:
    """Execute one full scraping pass and save outputs."""
    registry = asyncio.run(run_scrape(keywords, location))
    save_all(registry)

    # Future integrations (stubs in utils/storage.py)
    jobs = registry.all_jobs()
    notify_telegram(jobs)
    notify_email(jobs)
    save_to_db(jobs)

    log.info("Done. Check the '%s/' directory for output files.", config.OUTPUT_DIR)


# ─────────────────────────────────────────────────────────────────────────────
# Scheduled loop
# ─────────────────────────────────────────────────────────────────────────────

def run_scheduled(keywords: list[str], location: str, interval_minutes: int) -> None:
    """
    Run scraping in a loop every *interval_minutes* minutes.
    Press Ctrl-C to stop.
    """
    log.info("Scheduled mode: running every %d minute(s).", interval_minutes)
    while True:
        run_once(keywords, location)
        next_run = time.strftime("%H:%M:%S", time.localtime(time.time() + interval_minutes * 60))
        log.info("Next run at %s — sleeping…", next_run)
        time.sleep(interval_minutes * 60)


# ─────────────────────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="job_scraper",
        description="Multi-source job scraper with Playwright",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py
  python main.py --keywords "Python Developer" "Django" --location "Remote"
  python main.py --keywords "ML Engineer" --no-headless
  python main.py --remote-only
  python main.py --interval 60
  python main.py --sources linkedin indeed
        """,
    )

    # === CHANGE KEYWORDS HERE (via CLI) ===
    parser.add_argument(
        "--keywords", "-k",
        nargs="+",
        default=None,
        metavar="KEYWORD",
        help="Job search keywords (overrides config.py KEYWORDS)",
    )

    # === CHANGE LOCATION HERE (via CLI) ===
    parser.add_argument(
        "--location", "-l",
        default=None,
        metavar="LOCATION",
        help="Location filter, e.g. 'Remote', 'New York' (overrides config.py LOCATION)",
    )

    parser.add_argument(
        "--sources",
        nargs="+",
        choices=["linkedin", "indeed", "remotive", "weworkremotely", "glassdoor"],
        default=None,
        metavar="SOURCE",
        help="Sources to scrape (overrides config.py SOURCES flags)",
    )

    parser.add_argument(
        "--time-filter",
        choices=["24h", "week", "month", "any"],
        default=None,
        help="Only include jobs posted within this window",
    )

    parser.add_argument(
        "--remote-only",
        action="store_true",
        default=None,
        help="Post-filter to keep only remote listings",
    )

    parser.add_argument(
        "--no-headless",
        action="store_true",
        help="Run with a visible browser window (useful for debugging / CAPTCHA solving)",
    )

    parser.add_argument(
        "--interval",
        type=int,
        default=0,
        metavar="MINUTES",
        help="Run continuously every N minutes (0 = run once and exit)",
    )

    return parser.parse_args()


def apply_cli_overrides(args: argparse.Namespace) -> tuple[list[str], str]:
    """Apply CLI args on top of config.py defaults. Returns (keywords, location)."""
    if args.keywords:
        keywords = args.keywords
    else:
        keywords = config.KEYWORDS

    location = args.location if args.location is not None else config.LOCATION

    if args.no_headless:
        config.HEADLESS = False

    if args.remote_only is not None:
        config.REMOTE_ONLY = args.remote_only

    if args.time_filter:
        config.TIME_FILTER = args.time_filter

    if args.sources:
        # Disable all, then re-enable the specified ones
        for src in config.SOURCES:
            config.SOURCES[src] = src in args.sources

    interval = args.interval if args.interval > 0 else config.SCHEDULE_INTERVAL_MINUTES

    return keywords, location, interval


# ─────────────────────────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    args = parse_args()
    keywords, location, interval = apply_cli_overrides(args)

    if not keywords:
        log.error("No keywords provided. Edit config.py or pass --keywords.")
        sys.exit(1)

    try:
        if interval > 0:
            run_scheduled(keywords, location, interval)
        else:
            run_once(keywords, location)
    except KeyboardInterrupt:
        log.info("Interrupted by user — exiting.")
        sys.exit(0)
