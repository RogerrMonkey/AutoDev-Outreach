"""Scrape Indian tech companies from multiple sources.

Targets all kinds of tech companies in India — startups, mid-size, and large —
using public directories, job boards, and startup ecosystems.
"""

import logging
import random
import re
import time
from typing import Any
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from auto_outreach.config import Config
from auto_outreach.tracker.database import OutreachDB

logger = logging.getLogger(__name__)

# ── Multiple source categories ─────────────────────────────────
FUNDING_SOURCES = {
    "inc42": "https://inc42.com/buzz/tag/funding/",
    "yourstory": "https://yourstory.com/category/funding",
}

# Wellfound (AngelList) India tech companies — public pages
WELLFOUND_SOURCES = [
    "https://wellfound.com/location/india",
    "https://wellfound.com/location/bangalore",
    "https://wellfound.com/location/mumbai",
    "https://wellfound.com/location/delhi-ncr",
    "https://wellfound.com/location/hyderabad",
    "https://wellfound.com/location/pune",
]

# Curated list of well-known Indian tech companies (broad — not just startups)
# These are companies with active engineering teams in India
CURATED_COMPANIES = [
    {"name": "Razorpay", "website": "https://razorpay.com", "industry": "Fintech", "description": "Payment gateway and financial services platform for businesses in India"},
    {"name": "Zerodha", "website": "https://zerodha.com", "industry": "Fintech", "description": "India's largest stock broker with in-house tech team building trading platforms"},
    {"name": "Postman", "website": "https://postman.com", "industry": "Developer Tools", "description": "API development platform used by millions of developers worldwide"},
    {"name": "Browserstack", "website": "https://browserstack.com", "industry": "Developer Tools", "description": "Cloud-based testing platform for web and mobile apps"},
    {"name": "Freshworks", "website": "https://freshworks.com", "industry": "SaaS", "description": "Business software company building CRM, IT, and customer engagement products"},
    {"name": "Chargebee", "website": "https://chargebee.com", "industry": "SaaS", "description": "Subscription billing and revenue management platform"},
    {"name": "CleverTap", "website": "https://clevertap.com", "industry": "MarTech", "description": "Customer engagement and retention platform with real-time analytics"},
    {"name": "Hasura", "website": "https://hasura.io", "industry": "Developer Tools", "description": "Instant GraphQL and REST APIs on your data, open source engine"},
    {"name": "Sarvam AI", "website": "https://sarvam.ai", "industry": "AI/ML", "description": "Building full-stack AI for India — language models, speech, and translation"},
    {"name": "Krutrim", "website": "https://krutrim.com", "industry": "AI/ML", "description": "India's first AI unicorn building multilingual AI models and cloud infrastructure"},
    {"name": "Polygon", "website": "https://polygon.technology", "industry": "Web3/Blockchain", "description": "Ethereum scaling solution and blockchain infrastructure"},
    {"name": "5ire", "website": "https://5ire.org", "industry": "Web3/Blockchain", "description": "Sustainable blockchain ecosystem focusing on UN SDGs"},
    {"name": "Navi", "website": "https://navi.com", "industry": "Fintech", "description": "Digital-first financial services — insurance, loans, and investments"},
    {"name": "Groww", "website": "https://groww.in", "industry": "Fintech", "description": "Investment platform for stocks, mutual funds, and digital gold"},
    {"name": "CRED", "website": "https://cred.club", "industry": "Fintech", "description": "Credit card bill payment platform and fintech ecosystem"},
    {"name": "Meesho", "website": "https://meesho.com", "industry": "E-commerce", "description": "Social commerce platform enabling small businesses to sell online"},
    {"name": "PhonePe", "website": "https://phonepe.com", "industry": "Fintech", "description": "Digital payments platform and financial services super app"},
    {"name": "Swiggy", "website": "https://swiggy.com", "industry": "Consumer Tech", "description": "Food delivery, grocery, and quick commerce platform"},
    {"name": "Zomato", "website": "https://zomato.com", "industry": "Consumer Tech", "description": "Food delivery and restaurant discovery platform"},
    {"name": "Ola Electric", "website": "https://olaelectric.com", "industry": "EV/Hardware", "description": "Electric vehicle manufacturer building scooters, bikes, and cars"},
    {"name": "Dukaan", "website": "https://mydukaan.io", "industry": "SaaS", "description": "Platform for merchants to create and manage online stores"},
    {"name": "Yellow.ai", "website": "https://yellow.ai", "industry": "AI/ML", "description": "Enterprise AI platform for customer service automation"},
    {"name": "Haptik", "website": "https://haptik.ai", "industry": "AI/ML", "description": "Conversational AI platform for enterprise customer engagement"},
    {"name": "Whatfix", "website": "https://whatfix.com", "industry": "SaaS", "description": "Digital adoption platform for enterprise software onboarding"},
    {"name": "Druva", "website": "https://druva.com", "industry": "Cloud/SaaS", "description": "Cloud data protection and management platform for enterprises"},
    {"name": "Darwinbox", "website": "https://darwinbox.com", "industry": "HR Tech", "description": "Cloud-based HR management platform for enterprises"},
    {"name": "Leadsquared", "website": "https://leadsquared.com", "industry": "SaaS", "description": "Sales execution and marketing automation platform"},
    {"name": "MoEngage", "website": "https://moengage.com", "industry": "MarTech", "description": "Customer engagement platform with AI-powered insights"},
    {"name": "WebEngage", "website": "https://webengage.com", "industry": "MarTech", "description": "Full-stack customer engagement and retention platform"},
    {"name": "Sigmoid", "website": "https://sigmoid.com", "industry": "Data/AI", "description": "Data engineering and AI consulting for Fortune 500 companies"},
    {"name": "Sprinklr", "website": "https://sprinklr.com", "industry": "SaaS", "description": "Unified customer experience management platform"},
    {"name": "Licious", "website": "https://licious.in", "industry": "D2C", "description": "Fresh meat and seafood delivery platform with full supply chain"},
    {"name": "Simppl", "website": "https://simppl.ai", "industry": "AI/ML", "description": "AI-driven content moderation and trust & safety platform"},
    {"name": "Jupiter", "website": "https://jupiter.money", "industry": "Fintech", "description": "Digital banking app with savings, payments, and money management"},
    {"name": "Jar", "website": "https://myjar.app", "industry": "Fintech", "description": "Digital gold savings app making investing accessible"},
    {"name": "Apna", "website": "https://apna.co", "industry": "HR Tech", "description": "Jobs platform connecting blue and grey collar workers with employers"},
    {"name": "Rocketlane", "website": "https://rocketlane.com", "industry": "SaaS", "description": "Customer onboarding platform for professional services teams"},
    {"name": "Atlan", "website": "https://atlan.com", "industry": "Data/AI", "description": "Active metadata platform — the data catalog for modern data teams"},
    {"name": "Builder.ai", "website": "https://builder.ai", "industry": "Developer Tools", "description": "AI-powered software development platform for building apps without coding"},
    {"name": "Mindtickle", "website": "https://mindtickle.com", "industry": "SaaS", "description": "Revenue enablement platform for sales training and coaching"},
]


class IndiaScraper:
    """Scrape Indian tech companies from multiple sources."""

    def __init__(self, config: Config, db: OutreachDB):
        self.config = config
        self.db = db
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": config.scraper_user_agent,
        })

    def scrape(self, max_companies: int = 0) -> int:
        """Scrape all sources for Indian tech companies. Returns new companies added."""
        if max_companies <= 0:
            max_companies = self.config.scraper_max_companies

        logger.info("Starting Indian company scrape (max %d)", max_companies)
        added = 0

        # Strategy 1: Add curated companies (fast, reliable)
        curated_count = self._add_curated_companies(max_companies - added)
        added += curated_count
        logger.info("Curated companies: %d new", curated_count)

        if added >= max_companies:
            logger.info("Indian scrape complete: %d new companies", added)
            return added

        # Strategy 2: Scrape Wellfound/AngelList India pages
        for wf_url in WELLFOUND_SOURCES:
            if added >= max_companies:
                break
            wf_count = self._scrape_wellfound(wf_url, max_companies - added)
            added += wf_count

        if added >= max_companies:
            logger.info("Indian scrape complete: %d new companies", added)
            return added

        # Strategy 3: Scrape funding articles (inc42, YourStory)
        for source_name, url in FUNDING_SOURCES.items():
            if added >= max_companies:
                break
            count = self._scrape_funding_source(source_name, url, max_companies - added)
            added += count

        logger.info("Indian scrape complete: %d new companies", added)
        return added

    def _add_curated_companies(self, limit: int) -> int:
        """Add companies from the curated list. Returns count added."""
        added = 0
        # Shuffle to avoid always adding in same order
        shuffled = CURATED_COMPANIES.copy()
        random.shuffle(shuffled)

        for company in shuffled:
            if added >= limit:
                break
            result = self.db.add_company(
                name=company["name"],
                website=company["website"],
                description=company["description"],
                industry=company["industry"],
                location="India",
            )
            if result is not None:
                added += 1

        return added

    def _scrape_wellfound(self, url: str, limit: int) -> int:
        """Scrape Wellfound location pages for company listings. Returns new companies added."""
        logger.info("Scraping Wellfound: %s", url)
        try:
            resp = self.session.get(url, timeout=15)
            if resp.status_code != 200:
                logger.warning("Wellfound returned status %d for %s", resp.status_code, url)
                return 0
        except requests.RequestException:
            logger.debug("Failed to fetch Wellfound: %s", url)
            return 0

        soup = BeautifulSoup(resp.text, "lxml")
        added = 0

        # Wellfound company cards typically have links to company profiles
        for a_tag in soup.find_all("a", href=True):
            if added >= limit:
                break
            href = a_tag["href"]
            full_url = urljoin(url, href)
            parsed = urlparse(full_url)

            # Company profile pages on Wellfound: /company/companyname
            if "/company/" in parsed.path:
                company_data = self._extract_wellfound_company(full_url)
                if company_data:
                    result = self.db.add_company(
                        name=company_data["name"],
                        website=company_data["website"],
                        description=company_data.get("description", ""),
                        industry=company_data.get("industry", ""),
                        location="India",
                    )
                    if result is not None:
                        added += 1

                delay = random.uniform(self.config.scraper_min_delay, self.config.scraper_max_delay)
                time.sleep(delay)

        return added

    def _extract_wellfound_company(self, profile_url: str) -> dict[str, Any] | None:
        """Extract company data from a Wellfound profile page."""
        try:
            resp = self.session.get(profile_url, timeout=10)
            if resp.status_code != 200:
                return None
        except requests.RequestException:
            return None

        soup = BeautifulSoup(resp.text, "lxml")

        # Extract company name from page title or h1
        name = ""
        h1 = soup.find("h1")
        if h1:
            name = h1.get_text(strip=True)
        if not name:
            title = soup.find("title")
            if title:
                name = title.get_text(strip=True).split("|")[0].split("-")[0].strip()

        if not name or len(name) < 2:
            return None

        # Find the company's actual website (not wellfound URL)
        website = ""
        for a_tag in soup.find_all("a", href=True):
            href = a_tag["href"]
            if href.startswith("http") and "wellfound" not in href and "angel.co" not in href:
                parsed = urlparse(href)
                if parsed.netloc and "." in parsed.netloc:
                    # Skip social media links
                    if not any(s in parsed.netloc for s in [
                        "twitter.com", "facebook.com", "linkedin.com",
                        "instagram.com", "github.com", "google.com",
                        "youtube.com", "crunchbase.com",
                    ]):
                        website = f"{parsed.scheme}://{parsed.netloc}".lower()
                        break

        if not website:
            return None

        # Description from meta
        desc = ""
        meta = soup.find("meta", attrs={"name": "description"})
        if meta and meta.get("content"):
            desc = meta["content"]

        return {"name": name, "website": website, "description": desc}

    def _scrape_funding_source(self, source: str, url: str, limit: int) -> int:
        """Scrape one funding news source. Returns new companies added."""
        logger.info("Scraping %s: %s", source, url)
        try:
            resp = self.session.get(url, timeout=15)
            if resp.status_code != 200:
                logger.warning("%s returned status %d", source, resp.status_code)
                return 0
        except requests.RequestException:
            logger.exception("Failed to fetch %s", url)
            return 0

        soup = BeautifulSoup(resp.text, "lxml")
        added = 0

        # Extract article links
        links = set()
        for a_tag in soup.find_all("a", href=True):
            href = a_tag["href"]
            full = urljoin(url, href)
            parsed = urlparse(full)
            parts = [p for p in parsed.path.split("/") if p]
            if len(parts) >= 2 and parsed.netloc in urlparse(url).netloc:
                links.add(full)

        for article_url in list(links)[:limit * 3]:
            if added >= limit:
                break
            company = self._extract_company_from_article(article_url)
            if company:
                result = self.db.add_company(
                    name=company["name"],
                    website=company["website"],
                    description=company.get("description", "")[:500],
                    industry=company.get("industry", ""),
                    location=company.get("location", "India"),
                )
                if result is not None:
                    added += 1

            delay = random.uniform(self.config.scraper_min_delay, self.config.scraper_max_delay)
            time.sleep(delay)

        return added

    def _extract_company_from_article(self, url: str) -> dict[str, Any] | None:
        """Try to extract company name and website from a funding article."""
        try:
            resp = self.session.get(url, timeout=10)
            if resp.status_code != 200:
                return None
        except requests.RequestException:
            return None

        soup = BeautifulSoup(resp.text, "lxml")
        text = soup.get_text(separator=" ", strip=True)[:3000]

        # Look for company names
        name_match = re.search(
            r"([A-Z][A-Za-z0-9]+(?:\s[A-Z][A-Za-z0-9]+){0,2})\s*(?:,\s*a\s|has raised|raised|secures|bags)",
            text,
        )
        if not name_match:
            return None

        name = name_match.group(1).strip()
        if len(name) < 2 or len(name) > 50:
            return None

        # Try to find a website link
        website = ""
        for a_tag in soup.find_all("a", href=True):
            href = a_tag["href"]
            if href.startswith("http") and not any(
                d in href for d in ["inc42.com", "yourstory.com", "twitter.com",
                                     "facebook.com", "linkedin.com", "google.com"]
            ):
                parsed = urlparse(href)
                if parsed.netloc and "." in parsed.netloc:
                    website = f"{parsed.scheme}://{parsed.netloc}".lower()
                    break

        if not website:
            return None

        desc = ""
        meta = soup.find("meta", attrs={"name": "description"})
        if meta and meta.get("content"):
            desc = meta["content"]

        return {"name": name, "website": website, "description": desc, "location": "India"}
