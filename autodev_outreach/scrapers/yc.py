import logging
import random
import time
from typing import Any

import requests

from autodev_outreach.core.config import Config
from autodev_outreach.core.utils import normalize_url
from autodev_outreach.core.database import OutreachDB

logger = logging.getLogger(__name__)

# YC Algolia search API endpoint
ALGOLIA_APP_ID = "45BWZJ1SGC"
ALGOLIA_KEY_URL = "https://www.ycombinator.com/companies"
ALGOLIA_URL = f"https://{ALGOLIA_APP_ID}-dsn.algolia.net/1/indexes/*/queries"

LARGE_COMPANY_BLOCKLIST = {
    "airbnb", "doordash", "coinbase", "reddit", "stripe", "dropbox",
    "twitch", "gitlab", "figma", "notion", "airtable", "datadog",
    "cloudflare", "twilio", "hashicorp", "webflow", "zapier",
    "freshworks", "razorpay", "zomato", "swiggy", "zerodha",
    "browserstack", "postman", "amplitude", "segment", "pagerduty",
    "benchling", "brex", "deel", "rippling", "gusto", "lattice",
    "scale ai", "hugging face", "langchain", "pinecone", "weaviate",
    "supabase", "vercel", "linear", "retool", "sentry", "dagster",
    "cockroach labs", "grafana labs", "temporal", "sourcegraph",
}


class YCScraper:
    """Scrape YC startup directory via Algolia API."""

    def __init__(self, config: Config, db: OutreachDB):
        self.config = config
        self.db = db
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": config.scraper_user_agent,
            "Content-Type": "application/json",
        })
        self._api_key: str | None = None

    def _get_api_key(self) -> str:
        """Fetch the current Algolia API key from the YC companies page."""
        if self._api_key:
            return self._api_key

        import re
        resp = self.session.get(ALGOLIA_KEY_URL, timeout=15)
        resp.raise_for_status()
        match = re.search(r'window\.AlgoliaOpts\s*=\s*\{[^}]*"key"\s*:\s*"([^"]+)"', resp.text)
        if not match:
            raise RuntimeError("Could not find Algolia API key on YC page")
        self._api_key = match.group(1)
        logger.info("Fetched fresh Algolia API key")
        return self._api_key

    def scrape(self, max_companies: int = 0, batch: str = "") -> int:
        """Scrape companies from YC. Returns number of new companies added.

        Args:
            max_companies: Max companies to scrape (0 = use config default).
            batch: YC batch filter. Supports a single batch (e.g. 'S2024')
                OR a comma-separated list (e.g. 'W2025,S2024,W2024') to scrape
                multiple batches in one run. Empty = all batches.
                Results are deduplicated by website URL.
        """
        if max_companies <= 0:
            max_companies = self.config.scraper_max_companies

        # Parse comma-separated batches
        batches = [b.strip() for b in batch.split(",") if b.strip()] if batch else [""]
        if len(batches) > 1:
            logger.info("Starting YC scrape across %d batches: %s", len(batches), batches)
        else:
            batch_msg = f" (batch: {batches[0]})" if batches[0] else ""
            logger.info("Starting YC scrape (max %d companies%s)", max_companies, batch_msg)

        seen_websites: set[str] = set()
        added = 0

        for current_batch in batches:
            if added >= max_companies:
                break
            added += self._scrape_one_batch(
                current_batch,
                max_companies - added,
                seen_websites,
            )

        logger.info("Scrape complete: %d new companies added", added)
        return added

    def _scrape_one_batch(self, batch: str, max_companies: int, seen_websites: set[str]) -> int:
        """Scrape a single YC batch (or all batches if empty). Mutates seen_websites for dedup."""
        added = 0
        page = 0
        hits_per_page = 50

        while added < max_companies:
            try:
                companies = self._fetch_page(page, hits_per_page, batch=batch)
            except requests.RequestException:
                logger.exception("Failed to fetch page %d (batch=%s)", page, batch)
                break

            if not companies:
                logger.info("No more results at page %d (batch=%s)", page, batch or "ALL")
                break

            for company_data in companies:
                if added >= max_companies:
                    break

                name = company_data.get("name", "").strip()
                website = normalize_url(company_data.get("website", ""))
                description = company_data.get("one_liner", "") or company_data.get("long_description", "")
                industry = self._extract_industry(company_data)
                location = company_data.get("all_locations", "")
                is_hiring = bool(company_data.get("isHiring", False))
                yc_slug = company_data.get("slug", "")

                if not name or not website:
                    continue

                if website in seen_websites:
                    logger.debug("Skipping duplicate website across batches: %s", website)
                    continue

                if self.config.scraper_filter_large_companies and self._is_too_large(name):
                    logger.debug("Skipping large company: %s", name)
                    continue

                result = self.db.add_company(
                    name=name,
                    website=website,
                    description=description[:500] if description else "",
                    industry=industry,
                    location=location,
                    is_hiring=is_hiring,
                    yc_slug=yc_slug,
                )
                if result is not None:
                    added += 1
                    seen_websites.add(website)

            page += 1
            delay = random.uniform(self.config.scraper_min_delay, self.config.scraper_max_delay)
            time.sleep(delay)

        return added

    def _fetch_page(self, page: int, hits_per_page: int, batch: str = "") -> list[dict[str, Any]]:
        """Fetch a page of results from Algolia."""
        params = f"hitsPerPage={hits_per_page}&page={page}"
        
        # Add batch facet filter if specified (convert S2024 -> "Summer 2024", W2025 -> "Winter 2025")
        facet_filters = []
        if batch:
            batch_full = self._expand_batch(batch)
            facet_filters.append(f"batch:{batch_full}")

        request_body: dict[str, Any] = {
            "indexName": "YCCompany_production",
            "params": params,
        }
        if facet_filters:
            request_body["facetFilters"] = [[f] for f in facet_filters]

        payload = {"requests": [request_body]}

        api_key = self._get_api_key()
        headers = {
            "x-algolia-application-id": ALGOLIA_APP_ID,
            "x-algolia-api-key": api_key,
        }
        response = self.session.post(ALGOLIA_URL, json=payload, headers=headers, timeout=30)
        response.raise_for_status()

        data = response.json()
        results = data.get("results", [])
        if not results:
            return []

        return results[0].get("hits", [])

    @staticmethod
    def _extract_industry(data: dict[str, Any]) -> str:
        """Extract industry/sector from YC company data."""
        # Try different fields that may contain industry info
        industries = data.get("industries", [])
        if industries:
            return ", ".join(industries) if isinstance(industries, list) else str(industries)

        tags = data.get("tags", [])
        if tags:
            return ", ".join(tags[:3]) if isinstance(tags, list) else str(tags)

        return data.get("industry", "")

    @staticmethod
    def _normalize_url(url: str) -> str:
        return normalize_url(url)

    @staticmethod
    def _expand_batch(batch: str) -> str:
        """Convert batch shorthand to Algolia format: S2024 -> 'Summer 2024', W2025 -> 'Winter 2025'."""
        batch = batch.strip()
        if batch.startswith(("Summer ", "Winter ", "Fall ", "Spring ")):
            return batch  # Already in full format
        prefix_map = {"S": "Summer", "W": "Winter", "F": "Fall", "IK": "IK"}
        for code, full in prefix_map.items():
            if batch.upper().startswith(code) and batch[len(code):].isdigit():
                return f"{full} {batch[len(code):]}"
        return batch  # Return as-is if unparseable

    @staticmethod
    def _is_too_large(company_name: str) -> bool:
        return company_name.lower() in LARGE_COMPANY_BLOCKLIST

