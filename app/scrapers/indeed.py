import asyncio
import logging
from playwright.async_api import async_playwright, Page, Browser
from app.config import get_settings
from app.models import Job
from app.database import async_session
from sqlalchemy import select

logger = logging.getLogger(__name__)
settings = get_settings()


class IndeedScraper:
    """Scrapes Indeed job listings using Playwright."""

    BASE_URL = "https://www.indeed.com"

    def __init__(self):
        self.browser: Browser | None = None

    async def _launch_browser(self):
        pw = await async_playwright().start()
        self.browser = await pw.chromium.launch(
            headless=settings.scrape_headless,
            args=["--disable-blink-features=AutomationControlled"],
        )
        return pw

    async def _create_page(self) -> Page:
        context = await self.browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1920, "height": 1080},
        )
        page = await context.new_page()
        # Block unnecessary resources for speed
        await page.route(
            "**/*.{png,jpg,jpeg,gif,svg,ico,woff,woff2,ttf}",
            lambda route: route.abort(),
        )
        return page

    def _build_search_url(self, query: str, location: str, start: int = 0) -> str:
        from urllib.parse import quote_plus
        params = f"q={quote_plus(query)}&l={quote_plus(location)}"
        if start > 0:
            params += f"&start={start}"
        return f"{self.BASE_URL}/jobs?{params}"

    async def _extract_jobs_from_page(self, page: Page) -> list[dict]:
        """Extract job cards from a search results page."""
        jobs = []

        # Wait for job cards to load
        try:
            await page.wait_for_selector(
                '[class*="job_seen_beacon"], [class*="resultContent"], .tapItem',
                timeout=settings.scrape_timeout,
            )
        except Exception:
            logger.warning("Timeout waiting for job cards, page may be empty or blocked")
            return jobs

        # Extract data from each job card
        cards = await page.query_selector_all(
            '[class*="job_seen_beacon"], .tapItem'
        )

        for card in cards:
            try:
                job = await self._parse_card(card, page)
                if job:
                    jobs.append(job)
            except Exception as e:
                logger.debug(f"Error parsing card: {e}")
                continue

        return jobs

    async def _parse_card(self, card, page: Page) -> dict | None:
        """Parse a single job card element."""
        # Title
        title_el = await card.query_selector(
            'h2.jobTitle a, h2 a, [class*="jobTitle"] a, a[data-jk]'
        )
        if not title_el:
            return None

        title = (await title_el.inner_text()).strip()
        href = await title_el.get_attribute("href") or ""
        data_jk = await title_el.get_attribute("data-jk") or ""

        # Build full URL
        if href.startswith("/"):
            url = f"{self.BASE_URL}{href}"
        elif href.startswith("http"):
            url = href
        elif data_jk:
            url = f"{self.BASE_URL}/viewjob?jk={data_jk}"
        else:
            url = ""

        indeed_id = data_jk or href.split("jk=")[-1].split("&")[0] if "jk=" in href else title[:50]

        # Company
        company_el = await card.query_selector(
            '[data-testid="company-name"], [class*="company"], .companyName'
        )
        company = (await company_el.inner_text()).strip() if company_el else "Unknown"

        # Location
        loc_el = await card.query_selector(
            '[data-testid="text-location"], [class*="companyLocation"], .companyLocation'
        )
        location = (await loc_el.inner_text()).strip() if loc_el else None

        # Salary
        salary_el = await card.query_selector(
            '[class*="salary"], [class*="estimated-salary"], .salary-snippet-container'
        )
        salary = (await salary_el.inner_text()).strip() if salary_el else None

        # Snippet / description preview
        snippet_el = await card.query_selector(
            '.job-snippet, [class*="job-snippet"], .underShelfFooter'
        )
        snippet = (await snippet_el.inner_text()).strip() if snippet_el else None

        # Date posted
        date_el = await card.query_selector(
            '[class*="date"], .result-footer .date'
        )
        date_posted = (await date_el.inner_text()).strip() if date_el else None

        # Job type
        type_el = await card.query_selector('[class*="metadata"] .attribute_snippet')
        job_type = (await type_el.inner_text()).strip() if type_el else None

        return {
            "indeed_id": indeed_id,
            "title": title,
            "company": company,
            "location": location,
            "salary": salary,
            "job_type": job_type,
            "description": snippet,
            "url": url,
            "date_posted": date_posted,
        }

    async def scrape(
        self,
        query: str,
        location: str = "",
        max_pages: int | None = None,
    ) -> list[dict]:
        """
        Scrape Indeed for jobs matching query + location.
        Returns list of job dicts and saves to DB.
        """
        max_pages = max_pages or settings.max_pages
        all_jobs: list[dict] = []

        pw = await self._launch_browser()
        try:
            page = await self._create_page()

            for page_num in range(max_pages):
                start = page_num * 10
                url = self._build_search_url(query, location, start)
                logger.info(f"Scraping page {page_num + 1}: {url}")

                try:
                    await page.goto(url, wait_until="domcontentloaded", timeout=settings.scrape_timeout)
                    # Random delay to be polite
                    await asyncio.sleep(1.5 + (page_num * 0.5))
                except Exception as e:
                    logger.error(f"Error navigating to page {page_num + 1}: {e}")
                    break

                jobs = await self._extract_jobs_from_page(page)
                if not jobs:
                    logger.info(f"No jobs found on page {page_num + 1}, stopping")
                    break

                # Tag with search params
                for job in jobs:
                    job["search_query"] = query
                    job["search_location"] = location

                all_jobs.extend(jobs)
                logger.info(f"Found {len(jobs)} jobs on page {page_num + 1}")

            await page.close()
        finally:
            if self.browser:
                await self.browser.close()
            await pw.stop()

        # Save to database
        saved = await self._save_jobs(all_jobs)
        logger.info(f"Total: {len(all_jobs)} scraped, {saved} new saved to DB")

        return all_jobs

    async def _save_jobs(self, jobs: list[dict]) -> int:
        """Save jobs to database, skip duplicates."""
        saved_count = 0
        async with async_session() as session:
            for job_data in jobs:
                # Check if already exists
                result = await session.execute(
                    select(Job).where(Job.indeed_id == job_data["indeed_id"])
                )
                if result.scalar_one_or_none():
                    continue

                job = Job(**job_data)
                session.add(job)
                saved_count += 1

            await session.commit()
        return saved_count
