"""Scrape job board pages for contact emails.

Many startups publish hiring emails (talent@, jobs@, hiring@) on their
job listing pages hosted on Greenhouse, Lever, Ashby, and similar platforms.
"""

import logging
import re
from typing import Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from autodev_outreach.core.utils import extract_domain, sanitize_email

logger = logging.getLogger(__name__)

EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

# Job board URL patterns to try for a given company domain/name
JOB_BOARD_URLS = [
    # On-site paths
    "/careers",
    "/jobs",
    "/work-with-us",
    "/join-us",
    "/join",
    "/hiring",
    "/open-positions",
    # Greenhouse
    "https://boards.greenhouse.io/{slug}",
    # Lever
    "https://jobs.lever.co/{slug}",
    # Ashby
    "https://jobs.ashbyhq.com/{slug}",
    # Wellfound (formerly AngelList Talent)
    "https://wellfound.com/company/{slug}/jobs",
]

# Job-relevant email prefixes (these are the good ones we want)
JOB_EMAIL_PREFIXES = {
    "careers", "jobs", "hiring", "hr", "talent", "recruiting",
    "people", "team", "apply", "work",
}


class JobBoardScraper:
    """Scrape job board pages to find hiring-related contact emails."""

    def __init__(self, user_agent: str = "Mozilla/5.0 (compatible; AutoDevOutreach/1.0)",
                 timeout: int = 10):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": user_agent,
        })
        self.timeout = timeout

    def find_job_emails(self, website: str, company_name: str) -> list[str]:
        """Find hiring emails from a company's job board pages.

        Args:
            website: Company website URL (e.g. "https://stripe.com")
            company_name: Company name for slug generation

        Returns:
            List of validated email addresses found on job pages.
        """
        domain = extract_domain(website)
        slug = self._company_to_slug(company_name)
        found_emails: set[str] = set()

        for url_template in JOB_BOARD_URLS:
            url = self._build_url(url_template, website, slug)
            if not url:
                continue

            emails = self._scrape_page(url, domain)
            found_emails.update(emails)

            # If we found job-relevant emails, no need to check more boards
            job_emails = [e for e in found_emails if self._is_job_email(e)]
            if job_emails:
                break

        result = list(found_emails)
        if result:
            logger.info("Found %d job emails for %s: %s", len(result), company_name,
                        ", ".join(result[:3]))
        return result

    def _scrape_page(self, url: str, company_domain: str) -> list[str]:
        """Scrape a single page for email addresses."""
        try:
            resp = self.session.get(url, timeout=self.timeout, allow_redirects=True)
            if resp.status_code != 200:
                return []

            return self._extract_emails(resp.text, company_domain)

        except requests.RequestException:
            logger.debug("Could not fetch job page: %s", url)
            return []

    def _extract_emails(self, html: str, company_domain: str) -> list[str]:
        """Extract valid hiring emails from HTML content."""
        soup = BeautifulSoup(html, "lxml")
        text = soup.get_text(separator=" ")
        all_text = html + " " + text

        matches = EMAIL_PATTERN.findall(all_text)
        valid = []
        for email in matches:
            email = sanitize_email(email)
            if not email:
                continue
            if self._is_valid_job_email(email, company_domain):
                valid.append(email)

        return list(set(valid))

    # Prefixes that are NOT useful for job outreach (from job board context)
    BAD_PREFIXES = {
        "support", "noreply", "no-reply", "do-not-reply", "donotreply",
        "mailer-daemon", "postmaster", "abuse", "admin", "webmaster",
        "billing", "sales", "marketing", "newsletter", "unsubscribe",
        "notifications", "alerts", "system", "automated", "bot",
        "feedback", "privacy", "security", "compliance", "legal",
    }

    @staticmethod
    def _is_valid_job_email(email: str, company_domain: str) -> bool:
        """Check if email is a valid job-related contact."""
        local_part, _, domain = email.partition("@")
        if not local_part or not domain:
            return False
        # Must be from the company's domain (or a closely related one)
        if company_domain not in domain and domain not in company_domain:
            return False
        # Skip obvious junk
        if any(email.endswith(ext) for ext in (".png", ".jpg", ".svg", ".gif")):
            return False
        # Skip non-outreach prefixes
        prefix = local_part.split(".")[0]
        if prefix in JobBoardScraper.BAD_PREFIXES:
            return False
        return True

    @staticmethod
    def _is_job_email(email: str) -> bool:
        """Check if email has a job-relevant prefix."""
        local_part = email.split("@")[0]
        return local_part in JOB_EMAIL_PREFIXES

    @staticmethod
    def _build_url(template: str, website: str, slug: str) -> Optional[str]:
        """Build a URL from a template."""
        if template.startswith("/"):
            return urljoin(website.rstrip("/") + "/", template.lstrip("/"))
        if "{slug}" in template:
            return template.replace("{slug}", slug)
        return template

    @staticmethod
    def _company_to_slug(company_name: str) -> str:
        """Convert company name to URL slug."""
        slug = company_name.lower()
        slug = re.sub(r"[^a-z0-9]+", "-", slug)
        slug = slug.strip("-")
        return slug


