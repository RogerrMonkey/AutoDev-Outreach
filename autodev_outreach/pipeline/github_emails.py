"""Discover founder/employee emails from GitHub commit metadata.

GitHub commits expose real email addresses that aren't visible on profiles.
This module searches for company founders on GitHub and extracts emails from
their public commit events.
"""

import logging
import re
import time
from typing import Optional

import requests

logger = logging.getLogger(__name__)

# GitHub API base URL
GITHUB_API = "https://api.github.com"

# Emails to ignore (GitHub no-reply addresses and common fakes)
GITHUB_NOREPLY_PATTERN = re.compile(r"noreply|users\.noreply\.github\.com|github\.com$")

# Rate limit: GitHub unauthenticated = 60 req/hour, authenticated = 5000 req/hour
# We use unauthenticated by default but support a token via env var


class GitHubEmailFinder:
    """Find real email addresses from GitHub commit history."""

    def __init__(self, token: str = "", user_agent: str = "AutoDevOutreach/1.0"):
        self.session = requests.Session()
        self.session.headers.update({
            "Accept": "application/vnd.github+json",
            "User-Agent": user_agent,
        })
        if token:
            self.session.headers["Authorization"] = f"Bearer {token}"
        self._remaining_requests = 60  # Will be updated from response headers

    def find_founder_email(self, founder_name: str, company_domain: str) -> Optional[str]:
        """Search GitHub for a founder and extract their email from commit history.

        Returns the best email found (prioritizing company domain), or None.
        """
        if not founder_name or not company_domain:
            return None

        # Step 1: Search for the user on GitHub
        username = self._search_user(founder_name, company_domain)
        if not username:
            return None

        # Step 2: Get emails from their public events (commits)
        emails = self._get_commit_emails(username)
        if not emails:
            return None

        # Step 3: Pick the best email (prefer company domain)
        return self._pick_best_email(emails, company_domain)

    def find_company_emails(self, company_name: str, company_domain: str) -> list[str]:
        """Search GitHub for a company org and extract emails from member commits.

        Returns list of valid emails found.
        """
        if not company_name or not company_domain:
            return []

        # Search for org/user matching the company
        org_name = self._search_org(company_name)
        if not org_name:
            return []

        # Get members' commit emails
        emails = self._get_org_member_emails(org_name, company_domain)
        return emails

    def _search_user(self, name: str, domain: str) -> Optional[str]:
        """Search GitHub users by name. Returns best matching username or None."""
        if not self._can_request():
            return None

        # Clean name for search
        query = f"{name} in:name"
        try:
            resp = self._get(f"{GITHUB_API}/search/users", params={"q": query, "per_page": 5})
            if not resp:
                return None

            items = resp.get("items", [])
            if not items:
                logger.debug("No GitHub users found for '%s'", name)
                return None

            # Return the first result (best match by GitHub's ranking)
            username = items[0].get("login")
            logger.debug("Found GitHub user '%s' for '%s'", username, name)

            # Check if their profile email matches the domain
            profile = self._get(f"{GITHUB_API}/users/{username}")
            if profile and profile.get("email"):
                email = profile["email"].lower()
                if domain in email:
                    return username

            return username

        except Exception:
            logger.debug("GitHub user search failed for '%s'", name)
            return None

    def _search_org(self, company_name: str) -> Optional[str]:
        """Search for a GitHub organization matching the company name."""
        if not self._can_request():
            return None

        # Try common org name patterns
        slug = re.sub(r"[^a-z0-9]", "", company_name.lower())
        try:
            resp = self._get(f"{GITHUB_API}/orgs/{slug}")
            if resp and resp.get("login"):
                return resp["login"]
        except Exception:
            pass

        # Fall back to search
        try:
            resp = self._get(f"{GITHUB_API}/search/users",
                             params={"q": f"{company_name} type:org", "per_page": 3})
            if resp:
                items = resp.get("items", [])
                if items:
                    return items[0].get("login")
        except Exception:
            pass

        return None

    def _get_commit_emails(self, username: str) -> list[str]:
        """Extract emails from a user's public commit events."""
        if not self._can_request():
            return []

        try:
            resp = self._get(f"{GITHUB_API}/users/{username}/events/public",
                             params={"per_page": 30})
            if not resp:
                return []

            emails = set()
            for event in resp:
                if event.get("type") != "PushEvent":
                    continue
                payload = event.get("payload", {})
                for commit in payload.get("commits", []):
                    author = commit.get("author", {})
                    email = (author.get("email") or "").lower().strip()
                    if email and self._is_real_email(email):
                        emails.add(email)

            return list(emails)

        except Exception:
            logger.debug("Failed to get commit emails for '%s'", username)
            return []

    def _get_org_member_emails(self, org_name: str, domain: str, max_members: int = 5) -> list[str]:
        """Get emails from public members of a GitHub org."""
        if not self._can_request():
            return []

        try:
            resp = self._get(f"{GITHUB_API}/orgs/{org_name}/members",
                             params={"per_page": max_members})
            if not resp:
                return []

            all_emails = []
            for member in resp[:max_members]:
                username = member.get("login")
                if not username:
                    continue
                emails = self._get_commit_emails(username)
                # Only keep emails matching the company domain
                domain_emails = [e for e in emails if domain in e]
                all_emails.extend(domain_emails)

                if all_emails:  # Found one, that's enough
                    break

            return list(set(all_emails))

        except Exception:
            logger.debug("Failed to get org member emails for '%s'", org_name)
            return []

    def _get(self, url: str, params: dict = None) -> Optional[dict | list]:
        """Make a GitHub API GET request with rate limit tracking."""
        try:
            resp = self.session.get(url, params=params, timeout=10)
            # Track rate limits
            self._remaining_requests = int(resp.headers.get("X-RateLimit-Remaining", 0))
            if resp.status_code == 403 and self._remaining_requests == 0:
                logger.warning("GitHub API rate limit exceeded")
                return None
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException:
            return None

    # Stop issuing requests once the bucket gets shallow â€” leaves headroom
    # for other GitHub-based scrapers (github_trending) running in the same pipeline.
    RATE_LIMIT_FLOOR = 10

    def _can_request(self) -> bool:
        """Return True if we have enough API quota left to safely issue another request."""
        if self._remaining_requests < self.RATE_LIMIT_FLOOR:
            logger.warning(
                "GitHub API near rate limit (%d remaining, floor=%d) â€” skipping further calls",
                self._remaining_requests, self.RATE_LIMIT_FLOOR,
            )
            return False
        return True

    @staticmethod
    def _is_real_email(email: str) -> bool:
        """Check if a GitHub commit email is a real person's email (not bot/noreply)."""
        if GITHUB_NOREPLY_PATTERN.search(email):
            return False
        if email.endswith(".local"):
            return False
        if "@" not in email:
            return False
        # Must have a valid TLD
        parts = email.split("@")
        if len(parts) != 2 or "." not in parts[1]:
            return False
        return True

    @staticmethod
    def _pick_best_email(emails: list[str], preferred_domain: str) -> Optional[str]:
        """Pick the best email from a list, preferring the company domain."""
        # Prefer company domain emails
        domain_emails = [e for e in emails if preferred_domain in e]
        if domain_emails:
            return domain_emails[0]
        # Otherwise return any personal-looking email (not gmail/yahoo)
        personal = [e for e in emails
                    if not any(d in e for d in ["gmail.com", "yahoo.com", "hotmail.com",
                                                 "outlook.com", "protonmail.com"])]
        if personal:
            return personal[0]
        # Last resort: any email
        return emails[0] if emails else None

