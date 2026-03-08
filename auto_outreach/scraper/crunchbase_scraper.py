"""Scrape tech companies from Crunchbase public pages.

Crunchbase doesn't have a free API, so this scrapes their public company
listing pages and search results. Falls back to a curated list of
Crunchbase-sourced startups when rate-limited.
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

# Crunchbase public search/listing URLs
CRUNCHBASE_BASE = "https://www.crunchbase.com"
CRUNCHBASE_LISTS = [
    "/lists/recently-funded-companies",
    "/lists/recently-funded-seed",
    "/lists/recently-funded-series-a",
]

# Curated list of well-known startups commonly found on Crunchbase
# These are growth-stage startups with active engineering teams
CURATED_CRUNCHBASE = [
    {"name": "Vercel", "website": "https://vercel.com", "industry": "Developer Tools", "description": "Frontend cloud platform for building fast web experiences, creators of Next.js"},
    {"name": "Supabase", "website": "https://supabase.com", "industry": "Developer Tools", "description": "Open source Firebase alternative with PostgreSQL and real-time APIs"},
    {"name": "Railway", "website": "https://railway.app", "industry": "Developer Tools", "description": "Infrastructure platform for deploying and scaling applications instantly"},
    {"name": "Planetscale", "website": "https://planetscale.com", "industry": "Database", "description": "Serverless MySQL platform powered by Vitess, used by major tech companies"},
    {"name": "Resend", "website": "https://resend.com", "industry": "Developer Tools", "description": "Email API platform for developers, modern alternative to traditional email services"},
    {"name": "Neon", "website": "https://neon.tech", "industry": "Database", "description": "Serverless Postgres with branching, autoscaling, and bottomless storage"},
    {"name": "Turso", "website": "https://turso.tech", "industry": "Database", "description": "Edge database built on libSQL, the open contribution fork of SQLite"},
    {"name": "Convex", "website": "https://convex.dev", "industry": "Developer Tools", "description": "Fullstack TypeScript development platform with real-time backend"},
    {"name": "Trigger.dev", "website": "https://trigger.dev", "industry": "Developer Tools", "description": "Open source background jobs framework for TypeScript/JavaScript"},
    {"name": "Inngest", "website": "https://inngest.com", "industry": "Developer Tools", "description": "Durable workflow engine for building reliable serverless functions"},
    {"name": "Clerk", "website": "https://clerk.com", "industry": "Developer Tools", "description": "Complete user management and authentication platform for web apps"},
    {"name": "WorkOS", "website": "https://workos.com", "industry": "Developer Tools", "description": "Enterprise-ready authentication with SSO, SCIM, and directory sync APIs"},
    {"name": "Warp", "website": "https://warp.dev", "industry": "Developer Tools", "description": "Modern terminal with AI-powered command completion and team features"},
    {"name": "Linear", "website": "https://linear.app", "industry": "SaaS", "description": "Streamlined project management and issue tracking for software teams"},
    {"name": "Dub", "website": "https://dub.co", "industry": "SaaS", "description": "Open source link management infrastructure for modern marketing teams"},
    {"name": "Cal.com", "website": "https://cal.com", "industry": "SaaS", "description": "Open source scheduling infrastructure, alternative to Calendly"},
    {"name": "Tinybird", "website": "https://tinybird.co", "industry": "Data/Analytics", "description": "Real-time data platform for building data products and analytics APIs"},
    {"name": "Bun", "website": "https://bun.sh", "industry": "Developer Tools", "description": "All-in-one JavaScript runtime, bundler, transpiler, and package manager"},
    {"name": "Deno", "website": "https://deno.com", "industry": "Developer Tools", "description": "Secure runtime for JavaScript and TypeScript with built-in tooling"},
    {"name": "Fly.io", "website": "https://fly.io", "industry": "Cloud Infrastructure", "description": "Global application platform running full-stack apps close to users worldwide"},
    {"name": "Render", "website": "https://render.com", "industry": "Cloud Infrastructure", "description": "Unified cloud to build and run apps and websites with free TLS certificates"},
    {"name": "Modal", "website": "https://modal.com", "industry": "Cloud Infrastructure", "description": "Serverless cloud for AI/ML, data, and compute-intensive workloads"},
    {"name": "Replicate", "website": "https://replicate.com", "industry": "AI/ML", "description": "Run and fine-tune open-source AI models with a cloud API"},
    {"name": "Together AI", "website": "https://together.ai", "industry": "AI/ML", "description": "Cloud platform for building and running generative AI models"},
    {"name": "Anyscale", "website": "https://anyscale.com", "industry": "AI/ML", "description": "Platform for scaling AI and Python workloads with Ray"},
    {"name": "Weights & Biases", "website": "https://wandb.ai", "industry": "AI/ML", "description": "ML experiment tracking, dataset versioning, and model management platform"},
    {"name": "Hugging Face", "website": "https://huggingface.co", "industry": "AI/ML", "description": "AI community and platform for sharing models, datasets, and ML apps"},
    {"name": "LangChain", "website": "https://langchain.com", "industry": "AI/ML", "description": "Framework for building applications powered by language models"},
    {"name": "Pinecone", "website": "https://pinecone.io", "industry": "AI/ML", "description": "Vector database for building high-performance AI applications"},
    {"name": "Weaviate", "website": "https://weaviate.io", "industry": "AI/ML", "description": "Open source vector database for AI-native applications and search"},
    {"name": "Qdrant", "website": "https://qdrant.tech", "industry": "AI/ML", "description": "Open source vector similarity search engine and database"},
    {"name": "Mintlify", "website": "https://mintlify.com", "industry": "Developer Tools", "description": "Modern documentation platform for developer-first companies"},
    {"name": "Highlight", "website": "https://highlight.io", "industry": "Developer Tools", "description": "Open source full-stack monitoring with session replay and error tracking"},
    {"name": "Axiom", "website": "https://axiom.co", "industry": "Developer Tools", "description": "Log management and observability platform with unlimited data retention"},
    {"name": "Grafbase", "website": "https://grafbase.com", "industry": "Developer Tools", "description": "Serverless GraphQL platform for building and deploying APIs at the edge"},
    {"name": "Upstash", "website": "https://upstash.com", "industry": "Database", "description": "Serverless data platform with Redis, Kafka, and QStash for modern apps"},
    {"name": "Xata", "website": "https://xata.io", "industry": "Database", "description": "Serverless data platform with built-in search, analytics, and AI features"},
    {"name": "Lago", "website": "https://getlago.com", "industry": "Fintech", "description": "Open source metering and usage-based billing platform"},
    {"name": "Stigg", "website": "https://stigg.io", "industry": "SaaS", "description": "Pricing and packaging infrastructure for SaaS companies"},
    {"name": "Hyperline", "website": "https://hyperline.co", "industry": "Fintech", "description": "Billing infrastructure for B2B SaaS with subscription and usage pricing"},
]


class CrunchbaseScraper:
    """Scrape tech companies from Crunchbase public pages."""

    def __init__(self, config: Config, db: OutreachDB):
        self.config = config
        self.db = db
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": config.scraper_user_agent,
        })

    def scrape(self, max_companies: int = 0) -> int:
        """Scrape companies from Crunchbase. Returns new companies added."""
        if max_companies <= 0:
            max_companies = self.config.scraper_max_companies

        logger.info("Starting Crunchbase scrape (max %d)", max_companies)
        added = 0

        # Strategy 1: Add curated companies (fast, reliable)
        curated_count = self._add_curated_companies(max_companies - added)
        added += curated_count
        logger.info("Curated Crunchbase companies: %d new", curated_count)

        if added >= max_companies:
            logger.info("Crunchbase scrape complete: %d new companies", added)
            return added

        # Strategy 2: Scrape Crunchbase public listing pages
        for list_path in CRUNCHBASE_LISTS:
            if added >= max_companies:
                break
            count = self._scrape_listing_page(
                CRUNCHBASE_BASE + list_path, max_companies - added
            )
            added += count

        logger.info("Crunchbase scrape complete: %d new companies", added)
        return added

    def _add_curated_companies(self, limit: int) -> int:
        """Add companies from the curated Crunchbase list."""
        added = 0
        shuffled = CURATED_CRUNCHBASE.copy()
        random.shuffle(shuffled)

        for company in shuffled:
            if added >= limit:
                break
            result = self.db.add_company(
                name=company["name"],
                website=company["website"],
                description=company["description"],
                industry=company["industry"],
            )
            if result is not None:
                added += 1

        return added

    def _scrape_listing_page(self, url: str, limit: int) -> int:
        """Scrape a Crunchbase listing page for company links."""
        logger.info("Scraping Crunchbase listing: %s", url)
        try:
            resp = self.session.get(url, timeout=15)
            if resp.status_code != 200:
                logger.warning("Crunchbase returned status %d for %s", resp.status_code, url)
                return 0
        except requests.RequestException:
            logger.debug("Failed to fetch Crunchbase listing: %s", url)
            return 0

        soup = BeautifulSoup(resp.text, "lxml")
        added = 0

        # Look for organization profile links (/organization/company-slug)
        for a_tag in soup.find_all("a", href=True):
            if added >= limit:
                break
            href = a_tag["href"]
            full_url = urljoin(url, href)
            parsed = urlparse(full_url)

            if "/organization/" in parsed.path:
                company_data = self._extract_from_profile(full_url)
                if company_data:
                    result = self.db.add_company(
                        name=company_data["name"],
                        website=company_data["website"],
                        description=company_data.get("description", ""),
                        industry=company_data.get("industry", ""),
                    )
                    if result is not None:
                        added += 1

                delay = random.uniform(
                    self.config.scraper_min_delay, self.config.scraper_max_delay
                )
                time.sleep(delay)

        return added

    def _extract_from_profile(self, profile_url: str) -> dict[str, Any] | None:
        """Extract company data from a Crunchbase organization page."""
        try:
            resp = self.session.get(profile_url, timeout=10)
            if resp.status_code != 200:
                return None
        except requests.RequestException:
            return None

        soup = BeautifulSoup(resp.text, "lxml")

        # Company name
        name = ""
        h1 = soup.find("h1")
        if h1:
            name = h1.get_text(strip=True)
        if not name or len(name) < 2:
            return None

        # Find website link (not crunchbase.com itself)
        website = ""
        for a_tag in soup.find_all("a", href=True):
            href = a_tag["href"]
            if href.startswith("http") and "crunchbase.com" not in href:
                parsed = urlparse(href)
                if parsed.netloc and "." in parsed.netloc:
                    # Skip common social links
                    if not any(
                        s in parsed.netloc
                        for s in [
                            "twitter.com", "facebook.com", "linkedin.com",
                            "instagram.com", "github.com", "youtube.com",
                            "x.com",
                        ]
                    ):
                        website = f"{parsed.scheme}://{parsed.netloc}".lower()
                        break

        if not website:
            return None

        # Description
        desc = ""
        meta = soup.find("meta", attrs={"name": "description"})
        if meta and meta.get("content"):
            desc = meta["content"][:500]

        # Industry from structured data
        industry = ""
        for span in soup.find_all("span"):
            text = span.get_text(strip=True)
            if text in (
                "SaaS", "Fintech", "AI/ML", "Developer Tools", "Cloud Infrastructure",
                "Database", "E-commerce", "Health Tech", "EdTech", "MarTech",
            ):
                industry = text
                break

        return {"name": name, "website": website, "description": desc, "industry": industry}
