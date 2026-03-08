import logging
import re
from typing import Any, Optional
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from auto_outreach.config import Config
from auto_outreach.tracker.database import OutreachDB

logger = logging.getLogger(__name__)

EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

# Emails to skip (common false positives)
SKIP_EMAILS = {
    "example@example.com", "user@example.com", "email@example.com",
    "name@domain.com", "your@email.com", "test@test.com",
}

# Confidence scores by source
CONFIDENCE = {
    "scraped": 0.9,
    "contact_pattern": 0.7,
    "founder_pattern": 0.5,
    "fallback": 0.3,
}


# Max contacts per company — keep only the best ones to avoid spam and wasted LLM calls
MAX_CONTACTS_PER_COMPANY = 2


class EmailFinder:
    """Discover email addresses for companies using multiple strategies."""

    def __init__(self, config: Config, db: OutreachDB):
        self.config = config
        self.db = db
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": config.scraper_user_agent,
        })
        # Normalise candidate skills for matching
        self._candidate_skills = {s.lower() for s in config.candidate_skills}

    def find_all(self) -> int:
        """Find emails for all companies without contacts. Returns count of contacts added."""
        companies = self.db.get_companies_without_contacts()

        # Apply location filter if configured
        target_locs = self.config.target_locations
        if target_locs:
            before = len(companies)
            target_lower = [loc.lower() for loc in target_locs]
            companies = [
                c for c in companies
                if any(t in (c.get("location", "") or "").lower() for t in target_lower)
            ]
            logger.info("Location filter (%s): %d→%d companies", target_locs, before, len(companies))

        logger.info("Finding emails for %d companies", len(companies))

        total_added = 0
        for company in companies:
            added = self.find_emails(company)
            total_added += added

        logger.info("Email discovery complete: %d contacts added", total_added)
        return total_added

    def find_emails(self, company: dict[str, Any]) -> int:
        """Find emails for a single company. Returns number of contacts added."""
        website = company["website"]
        company_id = company["id"]
        domain = self._extract_domain(website)

        if not domain:
            logger.warning("Cannot extract domain from %s", website)
            return 0

        # Compute tech match score
        keywords = company.get("keywords", "") or ""
        match_score = self._compute_match_score(keywords)

        added = 0

        # Strategy 1: Scrape website pages for emails (highest confidence)
        scraped_emails = self._scrape_for_emails(website)
        for email_addr in scraped_emails:
            if added >= MAX_CONTACTS_PER_COMPANY:
                break
            result = self.db.add_contact(
                company_id=company_id,
                email=email_addr,
                role="",
                confidence_score=CONFIDENCE["scraped"],
                source="scraped",
            )
            if result is not None:
                self.db.update_contact_match_score(result, match_score)
                added += 1

        # Strategy 2: Generate pattern-based emails (only fill remaining slots)
        if added < MAX_CONTACTS_PER_COMPANY:
            pattern_emails = self._generate_patterns(domain)
            for email_addr, conf_key in pattern_emails:
                if added >= MAX_CONTACTS_PER_COMPANY:
                    break
                result = self.db.add_contact(
                    company_id=company_id,
                    email=email_addr,
                    role="",
                    confidence_score=CONFIDENCE[conf_key],
                    source="pattern",
                )
                if result is not None:
                    self.db.update_contact_match_score(result, match_score)
                    added += 1

        # Strategy 3: Fallback if nothing found
        if added == 0:
            fallback_email = f"careers@{domain}"
            result = self.db.add_contact(
                company_id=company_id,
                email=fallback_email,
                role="",
                confidence_score=CONFIDENCE["fallback"],
                source="fallback",
            )
            if result is not None:
                self.db.update_contact_match_score(result, match_score)
                added += 1

        logger.info(
            "Found %d contacts for %s (match_score=%.2f)",
            added, company.get("name", domain), match_score,
        )
        return added

    def _compute_match_score(self, keywords_str: str) -> float:
        """Compute overlap between company keywords and candidate skills. Returns 0.0-1.0."""
        if not keywords_str or not self._candidate_skills:
            return 0.0
        company_kw = {kw.strip().lower() for kw in keywords_str.split(",") if kw.strip()}
        if not company_kw:
            return 0.0
        overlap = self._candidate_skills & company_kw
        return len(overlap) / len(self._candidate_skills)

    def _scrape_for_emails(self, website: str) -> list[str]:
        """Scrape contact/about/team pages for email addresses."""
        found_emails: set[str] = set()

        for page_path in self.config.email_finder_pages:
            url = urljoin(website + "/", page_path.lstrip("/"))
            try:
                response = self.session.get(url, timeout=self.config.enrichment_timeout)
                if response.status_code == 200:
                    emails = self._extract_emails_from_html(response.text)
                    found_emails.update(emails)
            except requests.RequestException:
                logger.debug("Could not fetch %s", url)

        return list(found_emails)

    @staticmethod
    def _extract_emails_from_html(html: str) -> list[str]:
        """Extract email addresses from HTML content."""
        # Search in both raw HTML and text content
        soup = BeautifulSoup(html, "lxml")
        text = soup.get_text(separator=" ")
        all_text = html + " " + text

        matches = EMAIL_PATTERN.findall(all_text)

        # Filter out common false positives and image files
        valid_emails = []
        for email in matches:
            email_lower = email.lower()
            if email_lower in SKIP_EMAILS:
                continue
            # Skip image/asset file extensions
            if email_lower.endswith((".png", ".jpg", ".svg", ".gif", ".css", ".js")):
                continue
            valid_emails.append(email_lower)

        return list(set(valid_emails))

    def _generate_patterns(self, domain: str) -> list[tuple[str, str]]:
        """Generate pattern-based emails for a domain. Returns (email, confidence_key) pairs."""
        high_confidence = ["contact", "hello", "info"]
        medium_confidence = ["founder", "team", "jobs"]

        results = []
        for prefix in high_confidence:
            results.append((f"{prefix}@{domain}", "contact_pattern"))
        for prefix in medium_confidence:
            results.append((f"{prefix}@{domain}", "founder_pattern"))

        return results

    @staticmethod
    def _extract_domain(url: str) -> str:
        """Extract the domain from a URL."""
        parsed = urlparse(url)
        domain = parsed.netloc or parsed.path
        # Remove www. prefix
        if domain.startswith("www."):
            domain = domain[4:]
        return domain.lower()
