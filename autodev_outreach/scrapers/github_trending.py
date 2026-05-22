"""Scrape GitHub Trending for companies behind popular open-source projects.

Strategy:
    1. Fetch /trending?l=<lang>&since=weekly for python, javascript, typescript.
    2. Parse repo cards: author/org, repo name, description, stars, repo URL.
    3. For each org, hit https://github.com/<org> to find a homepage URL.
    4. If a homepage is found, add the org to the companies table with
       source='github_trending'. Skip personal repos (no org-level homepage).

Rotates User-Agents and waits 2-5s between requests to stay polite.
"""

import logging
import random
import re
import time
from typing import Any, Optional
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from autodev_outreach.core.config import Config
from autodev_outreach.core.database import OutreachDB

logger = logging.getLogger(__name__)

ROTATING_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:124.0) Gecko/20100101 Firefox/124.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
]

LANGUAGES = ["python", "javascript", "typescript"]

# Cap per scrape run to stay polite with GitHub's anonymous rate limit.
DEFAULT_RUN_CAP = 30


class GitHubTrendingScraper:
    """Scrape GitHub Trending pages and resolve org homepages into company rows."""

    def __init__(self, config: Config, db: OutreachDB):
        self.config = config
        self.db = db
        self.session = requests.Session()
        self.session.headers["User-Agent"] = random.choice(ROTATING_USER_AGENTS)
        self.session.headers["Accept"] = "text/html,application/xhtml+xml"

    def _rotate_ua(self) -> None:
        self.session.headers["User-Agent"] = random.choice(ROTATING_USER_AGENTS)

    def _polite_delay(self) -> None:
        time.sleep(random.uniform(2.0, 5.0))

    def scrape(self, max_companies: int = 0) -> int:
        """Scrape GitHub Trending and add resolved org homepages as companies.

        Returns number of NEW companies added (deduplicated by website URL via DB).
        Capped at DEFAULT_RUN_CAP per run to avoid GitHub rate limits.
        """
        if max_companies <= 0:
            max_companies = self.config.scraper_max_companies
        # Hard ceiling regardless of caller input.
        max_companies = min(max_companies, DEFAULT_RUN_CAP)

        logger.info("Starting GitHub Trending scrape (max %d, cap=%d)", max_companies, DEFAULT_RUN_CAP)
        added = 0
        seen_orgs: set[str] = set()

        for lang in LANGUAGES:
            if added >= max_companies:
                break
            url = f"https://github.com/trending/{lang}?since=weekly"
            cards = self._fetch_trending(url)
            logger.info("GitHub Trending %s: %d repo cards", lang, len(cards))

            for card in cards:
                if added >= max_companies:
                    break
                org = card["org"]
                if not org or org in seen_orgs:
                    continue
                seen_orgs.add(org)

                website, source = self._resolve_org_website(org, card.get("repo", ""))
                if not website:
                    logger.debug("Could not resolve any website for %s â€” skipping", org)
                    continue

                result = self.db.add_company(
                    name=card.get("display_name") or org,
                    website=website,
                    description=card.get("description", "")[:500],
                    industry="Open Source / Developer Tools",
                )
                if result is not None:
                    added += 1
                    logger.info(
                        "Added %s â†’ %s (%d stars, source=%s)",
                        org, website, card.get("stars", 0), source,
                    )

        logger.info("GitHub Trending scrape complete: %d new companies", added)
        return added

    def _resolve_org_website(self, org: str, repo: str = "") -> tuple[Optional[str], str]:
        """Resolve a GitHub org/user to a real website URL.

        Resolution order:
            1. Org sidebar website link (best signal).
            2. Pinned-repo homepage field on the repo card / repo's API homepage.
            3. Fallback: if the page looks like an organization, return github.com/<org>
               with source 'github_trending_fallback'.

        Returns (website_url, source_label). website_url is None when nothing usable found.
        """
        # 1. Try org sidebar website first (existing logic, kept for compatibility).
        primary = self._resolve_org_homepage(org)
        if primary:
            return primary, "github_trending"

        # 2. Try the trending repo's own homepage field via the unauthenticated repo page.
        if repo:
            repo_homepage = self._extract_repo_homepage(org, repo)
            if repo_homepage:
                return repo_homepage, "github_trending"

        # 3. Fallback: if the org page is an organization, use github.com/<org> as the URL.
        if self._is_organization_page(org):
            return f"https://github.com/{org}".lower(), "github_trending_fallback"

        return None, ""

    def _extract_repo_homepage(self, org: str, repo: str) -> Optional[str]:
        """Look at the repo page sidebar for the homepage field."""
        url = f"https://github.com/{org}/{repo}"
        self._rotate_ua()
        self._polite_delay()
        try:
            resp = self.session.get(url, timeout=15)
        except requests.RequestException:
            return None
        if resp.status_code != 200:
            return None
        soup = BeautifulSoup(resp.text, "lxml")
        for a_tag in soup.find_all("a", href=True):
            href = a_tag["href"].strip()
            if not href.startswith("http"):
                continue
            parsed = urlparse(href)
            host = parsed.netloc.lower()
            if not host or "." not in host:
                continue
            if any(s in host for s in ["github.com", "twitter.com", "x.com", "linkedin.com",
                                        "facebook.com", "instagram.com", "youtube.com",
                                        "discord.gg", "discord.com", "t.me"]):
                continue
            rel = " ".join(a_tag.get("rel") or [])
            itemprop = a_tag.get("itemprop") or ""
            if "url" in itemprop or "nofollow" in rel:
                return f"{parsed.scheme}://{host}".rstrip("/").lower()
        return None

    def _is_organization_page(self, org: str) -> bool:
        """Heuristic check that github.com/<org> is an organization, not a personal account."""
        url = f"https://github.com/{org}"
        self._rotate_ua()
        self._polite_delay()
        try:
            resp = self.session.get(url, timeout=15)
        except requests.RequestException:
            return False
        if resp.status_code != 200:
            return False
        text = resp.text.lower()
        # Organization pages render og:type=organization or contain "/orgs/<org>" links.
        if "og:type" in text and "organization" in text:
            return True
        if f"/orgs/{org.lower()}/" in text or f"/orgs/{org.lower()}\"" in text:
            return True
        return False

    def _fetch_trending(self, url: str) -> list[dict[str, Any]]:
        """Fetch a trending page and return parsed repo cards."""
        self._rotate_ua()
        self._polite_delay()
        try:
            resp = self.session.get(url, timeout=15)
        except requests.RequestException:
            logger.debug("Failed to fetch %s", url)
            return []
        if resp.status_code != 200:
            logger.debug("Trending %s returned HTTP %d", url, resp.status_code)
            return []

        soup = BeautifulSoup(resp.text, "lxml")
        cards: list[dict[str, Any]] = []

        for article in soup.find_all("article", class_="Box-row"):
            anchor = article.find("h2")
            if not anchor:
                continue
            link = anchor.find("a")
            if not link or not link.get("href"):
                continue

            path = link["href"].strip().lstrip("/")
            parts = [p for p in path.split("/") if p]
            if len(parts) < 2:
                continue
            org, repo = parts[0], parts[1]

            description_tag = article.find("p")
            description = description_tag.get_text(strip=True) if description_tag else ""

            stars = 0
            star_link = article.find("a", href=re.compile(r"/stargazers$"))
            if star_link:
                stars_text = star_link.get_text(strip=True).replace(",", "")
                if stars_text.isdigit():
                    stars = int(stars_text)

            cards.append({
                "org": org,
                "repo": repo,
                "display_name": org,
                "description": description,
                "stars": stars,
                "repo_url": f"https://github.com/{org}/{repo}",
            })

        return cards

    def _resolve_org_homepage(self, org: str) -> Optional[str]:
        """Visit github.com/<org> and try to extract the org's homepage URL."""
        url = f"https://github.com/{org}"
        self._rotate_ua()
        self._polite_delay()
        try:
            resp = self.session.get(url, timeout=15)
        except requests.RequestException:
            return None
        if resp.status_code != 200:
            return None

        soup = BeautifulSoup(resp.text, "lxml")

        # Org pages: `a[href][rel~="nofollow"]` in the sidebar usually points to the website.
        # User pages (no homepage) won't have this.
        for a_tag in soup.find_all("a", href=True):
            href = a_tag["href"].strip()
            if not href.startswith("http"):
                continue
            parsed = urlparse(href)
            host = parsed.netloc.lower()
            if not host or "." not in host:
                continue
            # Skip github + common social/dev sites
            if any(s in host for s in [
                "github.com", "twitter.com", "x.com", "linkedin.com",
                "facebook.com", "instagram.com", "youtube.com",
                "discord.gg", "discord.com", "t.me", "medium.com",
                "stackoverflow.com", "reddit.com",
            ]):
                continue
            # Org sidebar website link is typically annotated with itemprop="url" or rel
            rel = " ".join(a_tag.get("rel") or [])
            itemprop = a_tag.get("itemprop") or ""
            if "nofollow" in rel or "url" in itemprop:
                return f"{parsed.scheme}://{host}".rstrip("/").lower()

        # Fallback: meta description href on the org card
        return None
