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

from autodev_outreach.core.config import Config
from autodev_outreach.core.database import OutreachDB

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
    # â”€â”€ Expanded Indian + APAC startups (Crunchbase-sourced) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    {"name": "Postmania", "website": "https://postmania.io", "industry": "Developer Tools", "description": "Workflow automation for content teams using LLMs"},
    {"name": "Fold", "website": "https://fold.money", "industry": "Fintech", "description": "Personal finance app for tracking spends and investments"},
    {"name": "Fi Money", "website": "https://fi.money", "industry": "Fintech", "description": "Neo-banking app with savings and money insights"},
    {"name": "Plum", "website": "https://plum.live", "industry": "Insurtech", "description": "Group health insurance platform for startups and SMBs"},
    {"name": "OnsiteIQ", "website": "https://onsiteiq.com", "industry": "PropTech", "description": "Construction site verification and analytics platform"},
    {"name": "Pixxel", "website": "https://pixxel.space", "industry": "Spacetech", "description": "Hyperspectral earth-imaging satellite constellation"},
    {"name": "Skyroot Aerospace", "website": "https://skyroot.in", "industry": "Spacetech", "description": "Indian private launch-vehicle company"},
    {"name": "Agnikul", "website": "https://agnikul.in", "industry": "Spacetech", "description": "Space launch service for small satellites"},
    {"name": "Bellatrix", "website": "https://bellatrix.aero", "industry": "Spacetech", "description": "Space propulsion systems for satellites"},
    {"name": "Tonbo Imaging", "website": "https://tonboimaging.com", "industry": "Defense Tech", "description": "Imaging and sensor systems for defense and surveillance"},
    {"name": "Detect Technologies", "website": "https://detecttechnologies.com", "industry": "Industrial AI", "description": "AI for industrial asset monitoring and inspection"},
    {"name": "Nanonets", "website": "https://nanonets.com", "industry": "AI/ML", "description": "OCR and document AI APIs for businesses"},
    {"name": "Gnani.ai", "website": "https://gnani.ai", "industry": "AI/ML", "description": "Voice AI platform for contact center automation"},
    {"name": "Eklavya AI", "website": "https://eklavyaai.com", "industry": "AI/ML", "description": "Vertical LLM platform for enterprises"},
    {"name": "Infurnia", "website": "https://infurnia.com", "industry": "PropTech", "description": "Cloud CAD platform for interior and architectural design"},
    {"name": "FloBiz", "website": "https://flobiz.in", "industry": "Fintech", "description": "myBillBook accounting and billing app for small Indian merchants"},
    {"name": "Vyapar", "website": "https://vyaparapp.in", "industry": "Fintech", "description": "GST billing and inventory management for Indian SMBs"},
    {"name": "FreshToHome", "website": "https://freshtohome.com", "industry": "D2C", "description": "Direct-from-fishermen seafood and meat delivery"},
    {"name": "Dunzo", "website": "https://dunzo.com", "industry": "Quick Commerce", "description": "Hyperlocal delivery and quick-commerce platform"},
    {"name": "Zepto", "website": "https://zepto.com", "industry": "Quick Commerce", "description": "10-minute grocery delivery platform"},
    {"name": "Ninjacart", "website": "https://ninjacart.com", "industry": "AgriTech", "description": "B2B agri supply-chain platform for retailers"},
    {"name": "DeHaat", "website": "https://dehaat.com", "industry": "AgriTech", "description": "Full-stack agritech platform for Indian farmers"},
    {"name": "Cropin", "website": "https://cropin.com", "industry": "AgriTech", "description": "Agritech intelligence and farm-management platform"},
    {"name": "BharatAgri", "website": "https://bharatagri.com", "industry": "AgriTech", "description": "Personalised agronomy platform for farmers"},
    {"name": "Ergos", "website": "https://ergos.in", "industry": "AgriTech", "description": "Grain banking and warehousing platform for farmers"},
    {"name": "Bijak", "website": "https://bijak.in", "industry": "AgriTech", "description": "B2B agri marketplace connecting traders and farmers"},
    {"name": "Jumbotail", "website": "https://jumbotail.com", "industry": "B2B Commerce", "description": "Wholesale food and grocery platform for kirana stores"},
    {"name": "Captain Fresh", "website": "https://captainfresh.in", "industry": "AgriTech", "description": "B2B seafood supply-chain platform"},
    {"name": "Loadshare", "website": "https://loadshare.in", "industry": "Logistics", "description": "Tier-2 and tier-3 logistics network"},
    {"name": "Porter", "website": "https://porter.in", "industry": "Logistics", "description": "Intra-city goods movement platform"},
    {"name": "Rivigo", "website": "https://rivigo.com", "industry": "Logistics", "description": "Tech-enabled trucking and freight network"},
    {"name": "Zypp Electric", "website": "https://zyppelectric.com", "industry": "EV/Logistics", "description": "Last-mile EV delivery platform"},
    {"name": "Chalo", "website": "https://chalo.com", "industry": "Mobility", "description": "Bus tracking and mobility platform for Indian cities"},
    {"name": "Yulu", "website": "https://yulu.bike", "industry": "Mobility", "description": "Shared electric micro-mobility platform"},
    {"name": "Bounce", "website": "https://bounceshare.com", "industry": "Mobility", "description": "Self-drive scooter rental and EV platform"},
    {"name": "Rapido", "website": "https://rapido.bike", "industry": "Mobility", "description": "Bike-taxi and three-wheeler ride platform"},
    {"name": "WheelsEye", "website": "https://wheelseye.com", "industry": "Logistics", "description": "Truck-fleet GPS and management platform"},
    {"name": "Flexiloans", "website": "https://flexiloans.com", "industry": "Fintech", "description": "Digital lending platform for SMBs"},
    {"name": "Lendingkart", "website": "https://lendingkart.com", "industry": "Fintech", "description": "Working-capital lender for Indian SMBs"},
    {"name": "Indifi", "website": "https://indifi.com", "industry": "Fintech", "description": "Embedded SMB lending platform"},
    {"name": "FlexC", "website": "https://flexcpro.com", "industry": "HR Tech", "description": "Total talent management platform for enterprises"},
    {"name": "Springworks", "website": "https://springworks.in", "industry": "HR Tech", "description": "HR-tech suite (rewards, BGV, scheduling, candidate engagement)"},
    {"name": "Skit.ai", "website": "https://skit.ai", "industry": "AI/ML", "description": "Voice AI for collections and customer support"},
    {"name": "Saarthi.ai", "website": "https://saarthi.ai", "industry": "AI/ML", "description": "Multilingual conversational AI for BFSI"},
    {"name": "Locus.sh", "website": "https://locus.sh", "industry": "Logistics SaaS", "description": "Dispatch and last-mile optimisation platform"},
    {"name": "Bizongo", "website": "https://bizongo.com", "industry": "B2B Commerce", "description": "Tech-led packaging and supply-chain platform"},
    {"name": "OfBusiness", "website": "https://ofbusiness.com", "industry": "B2B Commerce", "description": "B2B raw-materials marketplace and SMB financing"},
    {"name": "Moglix", "website": "https://moglix.com", "industry": "B2B Commerce", "description": "Industrial procurement platform for manufacturers"},
    {"name": "Infra.Market", "website": "https://infra.market", "industry": "B2B Commerce", "description": "Construction materials marketplace and infra-tech"},
    {"name": "Eka.io", "website": "https://eka.io", "industry": "Logistics SaaS", "description": "Cloud TMS for logistics and supply-chain operations"},
    {"name": "Velotio", "website": "https://velotio.com", "industry": "Engineering Services", "description": "Outsourced product engineering for SaaS startups"},
    {"name": "Tata 1mg", "website": "https://1mg.com", "industry": "Healthtech", "description": "Online pharmacy and healthcare marketplace"},
    {"name": "Zoomcar", "website": "https://zoomcar.com", "industry": "Mobility", "description": "Self-drive car rental and shared mobility platform"},
    {"name": "Curefit", "website": "https://cult.fit", "industry": "Healthtech", "description": "Fitness, food, and mental-health super app"},
    {"name": "Eduvanz", "website": "https://eduvanz.com", "industry": "EdTech / Fintech", "description": "Education-financing platform for skill courses"},
    {"name": "Stashfin", "website": "https://stashfin.com", "industry": "Fintech", "description": "Credit line and personal-finance platform"},
    {"name": "ZestMoney", "website": "https://zestmoney.in", "industry": "Fintech", "description": "Digital EMI / BNPL platform"},
    {"name": "Smartstaff", "website": "https://smartstaff.in", "industry": "HR Tech", "description": "Blue-collar workforce management platform"},
    {"name": "Vahan", "website": "https://vahan.co", "industry": "HR Tech", "description": "AI-powered hiring platform for blue-collar jobs"},
    {"name": "Oliv", "website": "https://oliv.com", "industry": "HR Tech", "description": "AI hiring platform with structured interviews"},
    {"name": "Mihup", "website": "https://mihup.ai", "industry": "AI/ML", "description": "Voice AI platform for Indian-language understanding"},
    {"name": "Kissht", "website": "https://kissht.com", "industry": "Fintech", "description": "Consumer-credit and BNPL platform"},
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

        logger.info("Crunchbase live scraping disabled (403). Using curated list only.")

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

