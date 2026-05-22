import dns.resolver
import dns.exception
import logging
import re
from typing import Any, Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from autodev_outreach.core.config import Config
from autodev_outreach.core.utils import extract_domain, extract_emails_from_html, sanitize_email
from autodev_outreach.pipeline.github_emails import GitHubEmailFinder
from autodev_outreach.pipeline.job_boards import JobBoardScraper
from autodev_outreach.pipeline.hunter import find_emails_hunter
from autodev_outreach.pipeline.apollo import find_emails_apollo
from autodev_outreach.core.database import OutreachDB

logger = logging.getLogger(__name__)

EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

# Regex to detect Sentry DSN hashes and other hex-hash "emails"
HEX_HASH_PATTERN = re.compile(r"^[0-9a-f]{16,}$")

# Emails to skip (common false positives)
SKIP_EMAILS = {
    "example@example.com", "user@example.com", "email@example.com",
    "name@domain.com", "your@email.com", "test@test.com",
}

# Prefixes that are NOT useful for job outreach
BAD_PREFIXES = {
    "support", "noreply", "no-reply", "do-not-reply", "donotreply",
    "mailer-daemon", "postmaster", "abuse", "admin", "webmaster",
    "billing", "sales", "marketing", "newsletter", "unsubscribe",
    "notifications", "alerts", "system", "automated", "bot",
    "feedback", "privacy", "security", "compliance", "legal",
}

SKIP_PREFIXES = {
    "press", "media", "pr", "ir", "investor", "investors",
    "support", "help", "admin", "billing", "accessibility",
    "accommodation", "accommodations", "dpo", "import",
    "noreply", "no-reply", "donotreply", "do-not-reply",
    "bounce", "postmaster", "webmaster", "abuse", "spam",
    "legal", "compliance", "update", "newsletter", "notifications",
    # Generic / low-signal prefixes that almost never reach hiring people.
    "enterprise", "invite", "invitations", "events",
    "sales", "marketing", "partnerships", "partner",
}

DEPRIORITIZE_PREFIXES = {
    "careers", "jobs", "recruiting", "hr", "hiring",
    "contact", "info", "hello", "hi", "general",
}

PRIORITIZE_PREFIXES = {
    "founder", "ceo", "cto", "cpo", "cofounder", "co-founder",
}

# Domains that are error-tracking / analytics services, not real contacts
BAD_DOMAINS = {
    "sentry.io", "ingest.sentry.io", "ingest.us.sentry.io",
    "getsentry.com", "app.getsentry.com",
    "bugsnag.com", "rollbar.com", "airbrake.io",
    "datadog.com", "newrelic.com", "loggly.com",
    "eightfold.ai",  # error tracker subdomain
}

# Free mailbox providers are lower-signal for company hiring outreach.
FREE_MAILBOX_DOMAINS = {
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "outlook.com",
    "hotmail.com", "live.com", "icloud.com", "proton.me", "protonmail.com",
    "aol.com", "mail.com", "gmx.com", "yandex.com",
}

# Confidence scores by source
CONFIDENCE = {
    "scraped": 0.9,
    "scraped_jobs": 0.95,     # careers/jobs/hiring emails scraped from site
    "contact_pattern": 0.7,
    "jobs_pattern": 0.65,     # pattern-generated jobs/careers/hr
    "founder_pattern": 0.5,
    "fallback": 0.3,
}


# Max contacts per company â€” keep only the best ones to avoid spam and wasted LLM calls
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

        # Sub-finders (created lazily on first use to avoid import-time overhead)
        self._github_finder: Optional[GitHubEmailFinder] = None
        self._job_board_scraper: Optional[JobBoardScraper] = None

    def _get_github_finder(self) -> GitHubEmailFinder:
        """Lazily build a GitHubEmailFinder using GITHUB_PAT if set.

        Authenticated requests get 5000/hr vs 60/hr unauthenticated â€” without
        a token, the finder will hit the floor almost immediately and skip itself.
        """
        if self._github_finder is None:
            self._github_finder = GitHubEmailFinder(
                token=self.config.github_pat,
                user_agent=self.config.scraper_user_agent,
            )
        return self._github_finder

    def _get_job_board_scraper(self) -> JobBoardScraper:
        if self._job_board_scraper is None:
            self._job_board_scraper = JobBoardScraper(
                user_agent=self.config.scraper_user_agent,
                timeout=self.config.enrichment_timeout,
            )
        return self._job_board_scraper

    def find_all(self) -> int:
        """Find emails for all companies without contacts. Returns count of contacts added."""
        companies = self.db.get_companies_without_contacts()
        mx_cache: dict[str, bool] = {}

        # Apply location filter if configured
        target_locs = self.config.target_locations
        if target_locs:
            before = len(companies)
            target_lower = [loc.lower() for loc in target_locs]
            companies = [
                c for c in companies
                if any(t in (c.get("location", "") or "").lower() for t in target_lower)
            ]
            logger.info("Location filter (%s): %dâ†’%d companies", target_locs, before, len(companies))

        logger.info("Finding emails for %d companies", len(companies))

        total_added = 0
        for company in companies:
            added = self.find_emails(company, mx_cache)
            total_added += added

        logger.info("Email discovery complete: %d contacts added", total_added)
        return total_added

    def find_emails(self, company: dict[str, Any], mx_cache: dict[str, bool] | None = None) -> int:
        """Find emails for a single company. Returns number of contacts added."""
        website = company["website"]
        company_id = company["id"]
        domain = extract_domain(website)

        if not domain:
            logger.warning("Cannot extract domain from %s", website)
            return 0

        # Compute tech match score
        keywords = company.get("keywords", "") or ""
        match_score = self._compute_match_score(keywords)
        company_name = company.get("name", "")
        founder_name = company.get("founder_name", "") or ""
        yc_slug = (company.get("yc_slug", "") or "").strip()
        min_conf = float(self.config.min_confidence_threshold)
        mx_cache = mx_cache or {}

        added = 0

        def add_candidate(email_value: str, source: str, base_confidence: float, role: str = "") -> None:
            nonlocal added
            if added >= MAX_CONTACTS_PER_COMPANY:
                return

            sanitized = sanitize_email(email_value)
            if not sanitized:
                return
            if not _is_valid_contact_email(sanitized):
                return
            if _should_skip_email(sanitized):
                logger.debug("Skipping low-value contact email: %s", sanitized)
                return
            if not _is_company_domain_email(sanitized, domain):
                return

            email_domain = sanitized.split("@", 1)[1]
            if not _has_mx_record(email_domain, mx_cache):
                return

            if self.config.skip_careers_emails and _is_job_relevant_email(sanitized):
                return

            score = _score_email_prefix(sanitized)
            if score <= 0:
                return

            # Preserve trusted source confidence; apply prefix down-scoring to lower-signal sources.
            if source in {"pattern", "fallback", "job_board", "github_commit"}:
                confidence = min(base_confidence, score)
            else:
                confidence = base_confidence
            if confidence < min_conf and added > 0:
                return

            result = self.db.add_contact(
                company_id=company_id,
                email=sanitized,
                role=role,
                confidence_score=confidence,
                source=source,
            )
            if result is not None:
                self.db.update_contact_match_score(result, match_score)
                added += 1

        # Strategy 0: Hunter (highest quality)
        if self.config.use_hunter and self.config.hunter_api_key and added < MAX_CONTACTS_PER_COMPANY:
            for candidate in find_emails_hunter(domain, self.config.hunter_api_key):
                add_candidate(
                    email_value=str(candidate.get("email", "")),
                    source="hunter",
                    base_confidence=float(candidate.get("confidence", 0.8)),
                    role=str(candidate.get("role", "")),
                )

        # Strategy 0b: Apollo
        if self.config.use_apollo and self.config.apollo_api_key and added < MAX_CONTACTS_PER_COMPANY:
            for candidate in find_emails_apollo(domain, self.config.apollo_api_key):
                add_candidate(
                    email_value=str(candidate.get("email", "")),
                    source="apollo",
                    base_confidence=float(candidate.get("confidence", 0.85)),
                    role=str(candidate.get("role", "")),
                )

        # Strategy 0c: YC page founder emails
        if yc_slug and added < MAX_CONTACTS_PER_COMPANY:
            yc_email = self._get_founder_email_from_yc_page(yc_slug)
            if yc_email:
                add_candidate(yc_email, "yc_page", 0.9, "founder")

        # Strategy 1: GitHub commit emails (optional â€” requires both flag + GITHUB_PAT).
        gh_enabled = self.config.use_github_emails and bool(self.config.github_pat)
        if gh_enabled and founder_name and added < MAX_CONTACTS_PER_COMPANY:
            github_email = self._get_github_finder().find_founder_email(founder_name, domain)
            if github_email:
                add_candidate(github_email, "github_commit", 0.9, "founder")

        if gh_enabled and added < MAX_CONTACTS_PER_COMPANY and company_name:
            gh_emails = self._get_github_finder().find_company_emails(company_name, domain)
            for gh_email in gh_emails:
                add_candidate(gh_email, "github_commit", 0.85, "employee")

        # Strategy 2: Scrape website pages for emails
        if added < MAX_CONTACTS_PER_COMPANY:
            scraped_emails = self._scrape_for_emails(website)
            scraped_emails.sort(key=lambda e: (0 if _is_job_relevant_email(e) else 1))

            for email_addr in scraped_emails:
                conf = CONFIDENCE["scraped_jobs"] if _is_job_relevant_email(email_addr) else CONFIDENCE["scraped"]
                add_candidate(email_addr, "scraped", conf)

        # Strategy 3: Job board scraping (Greenhouse, Lever, etc.)
        if added < MAX_CONTACTS_PER_COMPANY:
            job_emails = self._get_job_board_scraper().find_job_emails(website, company_name)
            for jb_email in job_emails:
                add_candidate(jb_email, "job_board", CONFIDENCE["scraped_jobs"])

        # Strategy 4: Generate pattern-based emails (only fill remaining slots)
        if added < MAX_CONTACTS_PER_COMPANY:
            pattern_emails = self._generate_patterns(domain, mx_cache)
            for email_addr, conf_key in pattern_emails:
                add_candidate(email_addr, "pattern", CONFIDENCE[conf_key])

        # Strategy 5: Fallback if nothing found
        if added == 0:
            if _has_mx_record(domain, mx_cache):
                fallback_email = f"careers@{domain}"
                add_candidate(fallback_email, "fallback", CONFIDENCE["fallback"])

        logger.info(
            "Found %d contacts for %s (match_score=%.2f)",
            added, company.get("name", domain), match_score,
        )
        return added

    def find_founder_emails(self, domain: str, company_name: str = "", yc_slug: str = "") -> list[dict[str, Any]]:
        """Find and rank founder/team emails for manual investigation."""
        domain = extract_domain(domain if domain.startswith("http") else f"https://{domain}")
        if not domain:
            return []
        results: list[dict[str, Any]] = []

        if self.config.use_hunter and self.config.hunter_api_key:
            results.extend(find_emails_hunter(domain, self.config.hunter_api_key))
        if self.config.use_apollo and self.config.apollo_api_key:
            results.extend(find_emails_apollo(domain, self.config.apollo_api_key))
        if yc_slug:
            yc_email = self._get_founder_email_from_yc_page(yc_slug)
            if yc_email:
                results.append({"email": yc_email, "confidence": 0.9, "role": "founder", "source": "yc_page", "is_priority": True})

        website = f"https://{domain}"
        for email in self._scrape_for_emails(website):
            results.append({
                "email": email,
                "confidence": min(CONFIDENCE["scraped"], _score_email_prefix(email)),
                "role": "",
                "source": "scraped",
                "is_priority": _score_email_prefix(email) >= 0.8,
            })

        dedup: dict[str, dict[str, Any]] = {}
        for item in results:
            email_value = sanitize_email(str(item.get("email", "")))
            if not email_value or _should_skip_email(email_value):
                continue
            conf = float(item.get("confidence", 0.5))
            if email_value not in dedup or conf > float(dedup[email_value].get("confidence", 0.0)):
                item["email"] = email_value
                dedup[email_value] = item

        final = list(dedup.values())
        final.sort(key=lambda x: (not bool(x.get("is_priority")), -float(x.get("confidence", 0.0))))
        return final[:8]

    def _get_founder_email_from_yc_page(self, slug: str) -> str | None:
        """Try to extract non-generic emails from YC company page text."""
        url = f"https://www.ycombinator.com/companies/{slug}"
        try:
            resp = self.session.get(url, timeout=self.config.enrichment_timeout)
            if resp.status_code != 200:
                return None
        except requests.RequestException:
            return None

        soup = BeautifulSoup(resp.text, "lxml")
        text = soup.get_text(" ", strip=True)
        emails = re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)
        for email in emails:
            cleaned = sanitize_email(email)
            if not cleaned:
                continue
            prefix = cleaned.split("@", 1)[0].lower()
            if "ycombinator" in cleaned:
                continue
            if prefix in {"careers", "jobs", "info", "contact", "support", "hello", "hi", "press"}:
                continue
            if _is_valid_contact_email(cleaned):
                return cleaned
        return None

    def _compute_match_score(self, keywords_str: str) -> float:
        """Compute overlap between company keywords and candidate skills. Returns 0.0-1.0.

        Both sides are normalised to lowercase. A skill counts as a match if
        the company keyword is either a token-equal match OR appears as a
        substring of any candidate skill string. This catches cases like
        company keyword "react" when the candidate skill is
        "Full Stack Developer (React, Node)".
        """
        if not keywords_str or not self._candidate_skills:
            return 0.0
        company_kw = {kw.strip().lower() for kw in keywords_str.split(",") if kw.strip()}
        if not company_kw:
            return 0.0

        skills_lower = {s.lower() for s in self._candidate_skills}
        matched: set[str] = set()
        for kw in company_kw:
            if kw in skills_lower:
                matched.add(kw)
                continue
            # Substring fallback: e.g. kw="react" inside skill="full stack (react, node)".
            if any(kw in skill for skill in skills_lower):
                matched.add(kw)
        return len(matched) / len(self._candidate_skills)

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

        matches = extract_emails_from_html(all_text)

        valid_emails = []
        for email in matches:
            cleaned = sanitize_email(email)
            if cleaned and _is_valid_contact_email(cleaned):
                valid_emails.append(cleaned)

        return list(set(valid_emails))

    def _generate_patterns(self, domain: str, mx_cache: dict[str, bool]) -> list[tuple[str, str]]:
        """Generate pattern-based emails for a domain. Returns (email, confidence_key) pairs.

        Prioritizes job-relevant prefixes over generic ones.
        Only includes emails where the domain has valid MX records.
        """
        if not _has_mx_record(domain, mx_cache):
            logger.debug("No MX record for %s â€” skipping pattern generation", domain)
            return []

        # Job-relevant prefixes first (most likely to reach hiring people)
        job_prefixes = ["careers", "jobs", "hiring", "hr", "talent", "recruiting"]
        general_prefixes = ["hello", "info", "contact", "team"]

        results = []
        for prefix in job_prefixes:
            results.append((f"{prefix}@{domain}", "jobs_pattern"))
        for prefix in general_prefixes:
            results.append((f"{prefix}@{domain}", "contact_pattern"))

        return results

# â”€â”€ Module-level helper functions â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def _clean_email(email: str) -> Optional[str]:
    """Backward-compatible wrapper for sanitize_email."""
    return sanitize_email(email)


def _should_skip_email(email: str) -> bool:
    prefix = email.split("@", 1)[0].lower()
    if prefix in SKIP_PREFIXES:
        return True
    if prefix.isdigit():
        return True
    return False


def _score_email_prefix(email: str) -> float:
    prefix = email.split("@", 1)[0].lower()
    if prefix in SKIP_PREFIXES:
        return 0.0
    if prefix in PRIORITIZE_PREFIXES:
        return 0.95
    if prefix in DEPRIORITIZE_PREFIXES:
        return 0.2
    if "." in prefix and prefix.replace(".", "").isalpha():
        return 0.85
    if prefix.isalpha() and len(prefix) > 3:
        return 0.75
    return 0.5


def _is_valid_contact_email(email: str) -> bool:
    """Check if an email is a valid contact for job outreach (not junk/tracking/support)."""
    if email in SKIP_EMAILS:
        return False

    local_part, _, domain = email.partition("@")
    if not local_part or not domain:
        return False

    # Skip image/asset file extensions
    if email.endswith((".png", ".jpg", ".svg", ".gif", ".css", ".js")):
        return False

    # Skip Sentry DSN hashes and similar hex-hash identifiers
    if HEX_HASH_PATTERN.match(local_part):
        logger.debug("Skipping hex-hash email: %s", email)
        return False

    # Skip known error-tracking / analytics domains
    if any(domain == bad or domain.endswith("." + bad) for bad in BAD_DOMAINS):
        logger.debug("Skipping tracking-service email: %s", email)
        return False

    # Skip prefixes useless for job outreach
    prefix = local_part.split(".")[0]  # handle 'support.team@'
    if prefix in BAD_PREFIXES:
        logger.debug("Skipping non-outreach prefix: %s", email)
        return False
    if _should_skip_email(email):
        return False

    return True


def _is_company_domain_email(email: str, company_domain: str) -> bool:
    """Prefer company-domain addresses for outreach reliability."""
    _, _, email_domain = email.partition("@")
    if not email_domain:
        return False
    if email_domain in FREE_MAILBOX_DOMAINS:
        return False
    return email_domain == company_domain or email_domain.endswith("." + company_domain)


def _has_mx_record(domain: str, cache: dict[str, bool]) -> bool:
    """Check if a domain has valid MX records (can receive email)."""
    if domain in cache:
        return cache[domain]

    try:
        dns.resolver.resolve(domain, "MX")
        has_mx = True
    except dns.exception.DNSException:
        has_mx = False

    cache[domain] = has_mx
    if not has_mx:
        logger.debug("Domain %s has no MX records", domain)
    return has_mx


def _is_job_relevant_email(email: str) -> bool:
    """Check if an email is specifically job/careers related (higher priority)."""
    local_part = email.split("@")[0]
    job_keywords = {"careers", "jobs", "hiring", "hr", "talent", "recruiting", "people"}
    return local_part in job_keywords

