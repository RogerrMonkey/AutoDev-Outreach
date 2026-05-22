"""Scrape Indian tech companies from multiple sources.

Targets all kinds of tech companies in India â€” startups, mid-size, and large â€”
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

from autodev_outreach.core.config import Config
from autodev_outreach.core.database import OutreachDB

logger = logging.getLogger(__name__)

# Real browser User-Agent strings â€” rotate per request to look less bot-like.
ROTATING_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:124.0) Gecko/20100101 Firefox/124.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_4) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
]

# â”€â”€ Multiple source categories â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
FUNDING_SOURCES = {
    "inc42": "https://inc42.com/buzz/tag/funding/",
    "yourstory": "https://yourstory.com/category/funding",
}

# Wellfound (AngelList) India tech companies â€” public pages
WELLFOUND_SOURCES = [
    "https://wellfound.com/location/india",
    "https://wellfound.com/location/bangalore",
    "https://wellfound.com/location/mumbai",
    "https://wellfound.com/location/delhi-ncr",
    "https://wellfound.com/location/hyderabad",
    "https://wellfound.com/location/pune",
]

# Keep funding-source stage bounded so full pipeline does not appear hung.
FUNDING_ARTICLE_MULTIPLIER = 2
FUNDING_ARTICLE_CAP = 40
FUNDING_DELAY_MAX_SECONDS = 1.0

# Curated list of well-known Indian tech companies (broad â€” not just startups)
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
    {"name": "Sarvam AI", "website": "https://sarvam.ai", "industry": "AI/ML", "description": "Building full-stack AI for India â€” language models, speech, and translation"},
    {"name": "Krutrim", "website": "https://krutrim.com", "industry": "AI/ML", "description": "India's first AI unicorn building multilingual AI models and cloud infrastructure"},
    {"name": "Polygon", "website": "https://polygon.technology", "industry": "Web3/Blockchain", "description": "Ethereum scaling solution and blockchain infrastructure"},
    {"name": "5ire", "website": "https://5ire.org", "industry": "Web3/Blockchain", "description": "Sustainable blockchain ecosystem focusing on UN SDGs"},
    {"name": "Navi", "website": "https://navi.com", "industry": "Fintech", "description": "Digital-first financial services â€” insurance, loans, and investments"},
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
    {"name": "Atlan", "website": "https://atlan.com", "industry": "Data/AI", "description": "Active metadata platform â€” the data catalog for modern data teams"},
    {"name": "Builder.ai", "website": "https://builder.ai", "industry": "Developer Tools", "description": "AI-powered software development platform for building apps without coding"},
    {"name": "Mindtickle", "website": "https://mindtickle.com", "industry": "SaaS", "description": "Revenue enablement platform for sales training and coaching"},
    # â”€â”€ Expanded list (Indian + APAC startups, mid-stage tech) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    {"name": "Spinny", "website": "https://spinny.com", "industry": "Auto Tech", "description": "Used car retail platform with full-stack inspection and digital ownership"},
    {"name": "Cars24", "website": "https://cars24.com", "industry": "Auto Tech", "description": "Online platform for buying and selling pre-owned cars"},
    {"name": "BharatPe", "website": "https://bharatpe.com", "industry": "Fintech", "description": "QR-based payments and merchant lending platform"},
    {"name": "Khatabook", "website": "https://khatabook.com", "industry": "Fintech", "description": "Digital ledger app for small Indian merchants"},
    {"name": "OkCredit", "website": "https://okcredit.com", "industry": "Fintech", "description": "Credit ledger and bookkeeping app for small businesses"},
    {"name": "Slice", "website": "https://sliceit.com", "industry": "Fintech", "description": "Credit card and payment platform for young professionals"},
    {"name": "Cashfree", "website": "https://cashfree.com", "industry": "Fintech", "description": "Payments and banking infrastructure for businesses"},
    {"name": "Juspay", "website": "https://juspay.in", "industry": "Fintech", "description": "Payments orchestration and infrastructure platform"},
    {"name": "Pine Labs", "website": "https://pinelabs.com", "industry": "Fintech", "description": "Merchant commerce platform with POS and payments stack"},
    {"name": "Mobikwik", "website": "https://mobikwik.com", "industry": "Fintech", "description": "Mobile wallet and digital payments platform"},
    {"name": "Open", "website": "https://open.money", "industry": "Fintech", "description": "Neo-banking platform for SMBs and freelancers"},
    {"name": "Zoho", "website": "https://zoho.com", "industry": "SaaS", "description": "Suite of SaaS tools spanning CRM, finance, ops, and developer tooling"},
    {"name": "Zluri", "website": "https://zluri.com", "industry": "SaaS", "description": "SaaS management and IT-asset platform for enterprises"},
    {"name": "BrowserStack", "website": "https://browserstack.com", "industry": "Developer Tools", "description": "Cloud testing platform for cross-browser and mobile QA"},
    {"name": "LambdaTest", "website": "https://lambdatest.com", "industry": "Developer Tools", "description": "Cloud platform for cross-browser test automation and live testing"},
    {"name": "Tessell", "website": "https://tessell.com", "industry": "Developer Tools", "description": "Managed database-as-a-service platform across clouds"},
    {"name": "Acko", "website": "https://acko.com", "industry": "Insurtech", "description": "Digital-first general insurance company"},
    {"name": "Digit Insurance", "website": "https://godigit.com", "industry": "Insurtech", "description": "Digital insurance company simplifying policy issuance and claims"},
    {"name": "Pristyn Care", "website": "https://pristyncare.com", "industry": "Healthtech", "description": "Surgery-focused healthcare delivery platform"},
    {"name": "PharmEasy", "website": "https://pharmeasy.in", "industry": "Healthtech", "description": "Online pharmacy and digital health platform"},
    {"name": "Practo", "website": "https://practo.com", "industry": "Healthtech", "description": "Healthcare booking, telemedicine, and clinic management"},
    {"name": "Innovaccer", "website": "https://innovaccer.com", "industry": "Healthtech", "description": "Healthcare data platform for population health management"},
    {"name": "BrightChamps", "website": "https://brightchamps.com", "industry": "EdTech", "description": "Coding and STEM live-class platform for kids"},
    {"name": "Vedantu", "website": "https://vedantu.com", "industry": "EdTech", "description": "Live online tutoring platform for K-12 students"},
    {"name": "Unacademy", "website": "https://unacademy.com", "industry": "EdTech", "description": "Online education platform for test prep and skill courses"},
    {"name": "Cuemath", "website": "https://cuemath.com", "industry": "EdTech", "description": "Math learning platform with personalised live classes"},
    {"name": "Eruditus", "website": "https://eruditus.com", "industry": "EdTech", "description": "Executive education platform partnered with global universities"},
    {"name": "Scaler", "website": "https://scaler.com", "industry": "EdTech", "description": "Tech upskilling platform for software engineers"},
    {"name": "Newton School", "website": "https://newtonschool.co", "industry": "EdTech", "description": "Coding and tech bootcamp with placement support"},
    {"name": "Masai", "website": "https://masaischool.com", "industry": "EdTech", "description": "Income-share-based coding bootcamp for working professionals"},
    {"name": "Khaitan", "website": "https://khaitan.ai", "industry": "AI/ML", "description": "Document AI and OCR platform for back-office automation"},
    {"name": "Mad Street Den", "website": "https://madstreetden.com", "industry": "AI/ML", "description": "Computer vision and personalisation platform for retail"},
    {"name": "Niramai", "website": "https://niramai.com", "industry": "Healthtech AI", "description": "AI-based breast cancer screening using thermal imaging"},
    {"name": "Observe.AI", "website": "https://observe.ai", "industry": "AI/ML", "description": "Conversational intelligence platform for contact centers"},
    {"name": "Glance", "website": "https://glance.com", "industry": "Consumer Tech", "description": "AI-powered lock-screen content platform for smartphones"},
    {"name": "Dailyhunt", "website": "https://dailyhunt.in", "industry": "Consumer Tech", "description": "Indian-language news and content aggregation platform"},
    {"name": "ShareChat", "website": "https://sharechat.com", "industry": "Consumer Tech", "description": "Indian-language social media platform"},
    {"name": "InMobi", "website": "https://inmobi.com", "industry": "AdTech", "description": "Mobile advertising and discovery platform"},
    {"name": "Smytten", "website": "https://smytten.com", "industry": "D2C", "description": "Trial-led D2C product discovery marketplace"},
    {"name": "Mamaearth", "website": "https://mamaearth.in", "industry": "D2C", "description": "Personal-care brand with toxin-free product line"},
    {"name": "boAt", "website": "https://boat-lifestyle.com", "industry": "D2C", "description": "Consumer audio and wearable hardware brand"},
    {"name": "Wakefit", "website": "https://wakefit.co", "industry": "D2C", "description": "Direct-to-consumer mattress and home products brand"},
    {"name": "Lenskart", "website": "https://lenskart.com", "industry": "D2C", "description": "Eyewear retailer with online and offline distribution"},
    {"name": "Nykaa", "website": "https://nykaa.com", "industry": "E-commerce", "description": "Beauty and personal-care e-commerce platform"},
    {"name": "Udaan", "website": "https://udaan.com", "industry": "B2B Commerce", "description": "B2B e-commerce platform for Indian small businesses"},
    {"name": "Khatra", "website": "https://khatra.com", "industry": "Logistics", "description": "Logistics and supply-chain platform for manufacturers"},
    {"name": "Delhivery", "website": "https://delhivery.com", "industry": "Logistics", "description": "Supply chain services and logistics for e-commerce"},
    {"name": "Shiprocket", "website": "https://shiprocket.in", "industry": "Logistics", "description": "Shipping and logistics aggregator for e-commerce sellers"},
    {"name": "BlackBuck", "website": "https://blackbuck.com", "industry": "Logistics", "description": "Trucking platform for inter-city freight"},
    {"name": "Locus", "website": "https://locus.sh", "industry": "Logistics SaaS", "description": "Last-mile delivery optimisation platform"},
    {"name": "Fynd", "website": "https://fynd.com", "industry": "Retail Tech", "description": "Omnichannel retail platform connecting offline stores online"},
    {"name": "PineCone Capital", "website": "https://pinecone.in", "industry": "Fintech", "description": "Wealth-tech platform for Indian retail investors"},
    {"name": "Spotdraft", "website": "https://spotdraft.com", "industry": "LegalTech", "description": "AI-powered contract lifecycle management platform"},
    {"name": "Leena AI", "website": "https://leena.ai", "industry": "AI/ML", "description": "Conversational AI platform for HR and IT operations"},
    {"name": "BoldCare", "website": "https://boldcare.in", "industry": "Healthtech", "description": "Men's sexual-health platform with telehealth and prescriptions"},
    {"name": "Cure.fit", "website": "https://cure.fit", "industry": "Healthtech", "description": "Health and fitness platform with gyms, food, and mind apps"},
    {"name": "HealthifyMe", "website": "https://healthifyme.com", "industry": "Healthtech", "description": "AI-powered health and weight-loss platform"},
    {"name": "Hyperface", "website": "https://hyperface.co", "industry": "Fintech", "description": "Credit-card-as-a-service infrastructure for fintechs and brands"},
    {"name": "Setu", "website": "https://setu.co", "industry": "Fintech", "description": "API platform for embedded finance products"},
    {"name": "Decentro", "website": "https://decentro.tech", "industry": "Fintech", "description": "Banking, payments, and lending APIs for businesses"},
    {"name": "Razorpay X", "website": "https://x.razorpay.com", "industry": "Fintech", "description": "Business banking platform from Razorpay"},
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

    def _rotate_ua(self) -> None:
        """Pick a new random User-Agent for the next request."""
        self.session.headers["User-Agent"] = random.choice(ROTATING_USER_AGENTS)

    def _polite_delay(self, min_s: float = 3.0, max_s: float = 5.0) -> None:
        """Sleep a random 3-5s to avoid rate-limit triggers."""
        time.sleep(random.uniform(min_s, max_s))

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

        # Strategy 2: Wellfound live scraping (best-effort).
        # Uses rotating User-Agents and 3-5s delays. Silently skips on 403.
        for w_url in WELLFOUND_SOURCES:
            if added >= max_companies:
                break
            try:
                count = self._scrape_wellfound(w_url, max_companies - added)
                added += count
            except Exception:
                logger.debug("Wellfound %s failed â€” continuing", w_url)
                continue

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
        """Scrape Wellfound location pages for company listings. Returns new companies added.

        Uses rotating User-Agents and 3-5s delays. Silently skips (returns 0)
        on 403 / connection errors rather than crashing the pipeline.
        """
        logger.info("Scraping Wellfound: %s", url)
        self._rotate_ua()
        self._polite_delay()
        try:
            resp = self.session.get(url, timeout=15)
            if resp.status_code == 403:
                logger.debug("Wellfound 403 for %s â€” skipping silently", url)
                return 0
            if resp.status_code != 200:
                logger.debug("Wellfound returned status %d for %s â€” skipping", resp.status_code, url)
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
        self._rotate_ua()
        self._polite_delay()
        try:
            resp = self.session.get(profile_url, timeout=10)
            if resp.status_code in (403, 429):
                return None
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

        max_candidates = min(limit * FUNDING_ARTICLE_MULTIPLIER, FUNDING_ARTICLE_CAP)
        candidate_urls = list(links)[:max_candidates]
        logger.info("%s funding candidates: %d (cap=%d)", source, len(candidate_urls), max_candidates)

        processed = 0
        for article_url in candidate_urls:
            if added >= limit:
                break
            processed += 1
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

            if processed % 10 == 0:
                logger.info("%s funding progress: %d/%d processed, %d added", source, processed, len(candidate_urls), added)

            # Funding pages can contain many noisy links; keep delay short to avoid long apparent hangs.
            delay_max = min(self.config.scraper_max_delay, FUNDING_DELAY_MAX_SECONDS)
            delay_min = min(self.config.scraper_min_delay, delay_max)
            if delay_max > 0:
                time.sleep(random.uniform(delay_min, delay_max))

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

