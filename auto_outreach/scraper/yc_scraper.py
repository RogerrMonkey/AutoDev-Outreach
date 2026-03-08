import logging
import random
import time
from typing import Any
from urllib.parse import urlparse

import requests

from auto_outreach.config import Config
from auto_outreach.tracker.database import OutreachDB

logger = logging.getLogger(__name__)

# YC Algolia search API endpoint
ALGOLIA_APP_ID = "45BWZJ1SGC"
ALGOLIA_KEY_URL = "https://www.ycombinator.com/companies"
ALGOLIA_URL = f"https://{ALGOLIA_APP_ID}-dsn.algolia.net/1/indexes/*/queries"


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
            batch: YC batch filter (e.g. 'S2024', 'W2025'). Empty = all batches.
        """
        if max_companies <= 0:
            max_companies = self.config.scraper_max_companies

        batch_msg = f" (batch: {batch})" if batch else ""
        logger.info("Starting YC scrape (max %d companies%s)", max_companies, batch_msg)
        added = 0
        page = 0
        hits_per_page = 50

        while added < max_companies:
            try:
                companies = self._fetch_page(page, hits_per_page, batch=batch)
            except requests.RequestException:
                logger.exception("Failed to fetch page %d", page)
                break

            if not companies:
                logger.info("No more results at page %d", page)
                break

            for company_data in companies:
                if added >= max_companies:
                    break

                name = company_data.get("name", "").strip()
                website = self._normalize_url(company_data.get("website", ""))
                description = company_data.get("one_liner", "") or company_data.get("long_description", "")
                industry = self._extract_industry(company_data)
                location = company_data.get("all_locations", "")
                is_hiring = bool(company_data.get("isHiring", False))
                yc_slug = company_data.get("slug", "")

                if not name or not website:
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

            page += 1
            # Rate limiting
            delay = random.uniform(self.config.scraper_min_delay, self.config.scraper_max_delay)
            time.sleep(delay)

        logger.info("Scrape complete: %d new companies added", added)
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
    def _normalize_url(url: str) -> str:
        """Normalize a URL: ensure scheme, strip trailing slash."""
        url = url.strip()
        if not url:
            return ""

        if not url.startswith(("http://", "https://")):
            url = "https://" + url

        parsed = urlparse(url)
        # Reconstruct with just scheme + netloc (strip trailing slashes, paths, etc.)
        normalized = f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
        return normalized.lower()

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
