import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from autodev_outreach.core.config import Config
from autodev_outreach.core.database import OutreachDB

logger = logging.getLogger(__name__)

# Common tech keywords to look for on company websites
TECH_KEYWORDS = [
    "python", "javascript", "typescript", "react", "nextjs", "next.js",
    "node", "golang", "rust", "java", "kubernetes", "docker", "aws",
    "gcp", "azure", "machine learning", "ai", "blockchain", "solidity",
    "web3", "api", "saas", "devops", "postgresql", "mongodb", "redis",
    "graphql", "tensorflow", "pytorch", "llm", "nlp", "computer vision",
    "fintech", "healthtech", "edtech", "infrastructure", "database",
    "security", "analytics", "automation", "cloud", "mobile", "ios", "android",
    "vue", "angular", "django", "flask", "fastapi", "rails", "ruby",
    "swift", "kotlin", "c++", "c#", ".net", "tailwind", "firebase",
]

# Keywords that indicate active hiring
HIRING_KEYWORDS = [
    "we're hiring", "we are hiring", "join our team", "open positions",
    "careers", "job openings", "apply now", "hiring", "job listing",
    "work with us", "join us", "open roles",
]


class WebsiteEnricher:
    """Enrich company data by scraping their websites."""

    def __init__(self, config: Config, db: OutreachDB):
        self.config = config
        self.db = db
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": config.scraper_user_agent,
        })

    def enrich_all(self) -> int:
        """Enrich all companies missing product_description. Returns count enriched."""
        companies = self.db.get_companies_without_enrichment()
        logger.info("Found %d companies to enrich", len(companies))

        enriched = 0
        with ThreadPoolExecutor(max_workers=self.config.enrichment_max_workers) as executor:
            futures = {
                executor.submit(self._enrich_one, company): company
                for company in companies
            }
            for future in as_completed(futures):
                if future.result():
                    enriched += 1

        logger.info("Enrichment complete: %d/%d companies enriched", enriched, len(companies))
        return enriched

    def _enrich_one(self, company: dict[str, Any]) -> bool:
        thread_db = OutreachDB(self.config.db_path)
        try:
            thread_enricher = WebsiteEnricher(self.config, thread_db)
            return thread_enricher.enrich(company)
        finally:
            thread_db.close()

    def enrich(self, company: dict[str, Any]) -> bool:
        """Enrich a single company. Returns True if data was found."""
        website = company["website"]
        company_id = company["id"]
        logger.info("Enriching: %s (%s)", company["name"], website)

        all_text = ""
        meta_description = ""

        for page_path in self.config.enrichment_pages:
            url = urljoin(website + "/", page_path.lstrip("/"))
            content = self._fetch_page(url)
            if content:
                soup = BeautifulSoup(content, "lxml")

                # Get meta description from homepage
                if page_path == "/" and not meta_description:
                    meta_description = self._extract_meta_description(soup)

                page_text = self._extract_text(soup)
                all_text += " " + page_text

        if not all_text.strip():
            logger.warning("No content found for %s", website)
            return False

        mission = self._extract_mission(all_text, meta_description)
        product_desc = meta_description or self._extract_product_description(all_text)
        keywords = self._extract_keywords(all_text)

        # Detect hiring signals from website content
        is_hiring = company.get("is_hiring", False) or self._detect_hiring(all_text)

        # Try to find founder name from YC page
        founder_name = ""
        yc_slug = company.get("yc_slug", "")
        if yc_slug:
            founder_name = self._fetch_founder_from_yc(yc_slug)

        # Fallback: try to detect founder/CEO from about page text
        if not founder_name:
            founder_name = self._extract_founder_name(all_text)

        self.db.update_company_enrichment(
            company_id=company_id,
            mission=mission[:500] if mission else "",
            product_description=product_desc[:500] if product_desc else "",
            keywords=keywords,
            founder_name=founder_name,
            is_hiring=is_hiring,
        )

        # Save RAG enrichment text for deeper personalization in email generation
        rag_text = self._build_rag_text(company["name"], meta_description, mission,
                                         product_desc, keywords, all_text)
        if rag_text:
            self.db.save_company_embedding(company_id, rag_text, keywords)

        logger.info(
            "Enriched %s: keywords=%s, founder=%s, hiring=%s",
            company["name"], keywords[:80], founder_name or "N/A", is_hiring,
        )
        return True

    def _fetch_page(self, url: str) -> Optional[str]:
        """Fetch a page, return HTML content or None."""
        try:
            response = self.session.get(url, timeout=self.config.enrichment_timeout)
            if response.status_code == 200:
                return response.text
        except requests.RequestException:
            logger.debug("Could not fetch %s", url)
        return None

    def _fetch_founder_from_yc(self, slug: str) -> str:
        """Scrape founder name from YC company page."""
        url = f"https://www.ycombinator.com/companies/{slug}"
        try:
            response = self.session.get(url, timeout=self.config.enrichment_timeout)
            if response.status_code != 200:
                return ""
            soup = BeautifulSoup(response.text, "lxml")

            # Strategy 1: Find "Active Founders" section â€” most reliable
            af_tag = soup.find(string=re.compile(r"^Active Founders$"))
            if af_tag:
                container = af_tag.find_parent()
                if container:
                    container = container.find_parent()
                if container:
                    text = container.get_text(separator="|", strip=True)
                    # Pattern: "Active Founders|Name|Role|Bio|Name|Role|Bio..."
                    parts = [p.strip() for p in text.split("|") if p.strip()]
                    for i, part in enumerate(parts):
                        if re.search(r"Founder|CEO|CTO|Co-founder", part, re.I) and i > 0:
                            candidate = parts[i - 1]
                            # Must look like a person's name, not a section header
                            if (re.match(r"^[A-Z][a-z]+ (?:[A-Z]\.? )?[A-Z][a-z]+$", candidate)
                                    and candidate.lower() not in ("active founders",)):
                                return candidate
                    return ""

            # Strategy 2: Look for Name|Role pattern in grandparent divs
            for tag in soup.find_all(string=re.compile(r"Co-[Ff]ounder|^CEO$|^CTO$|^Founder$")):
                parent = tag.find_parent()
                if parent:
                    gp = parent.find_parent()
                    if gp:
                        ggp = gp.find_parent()
                        if ggp:
                            text = ggp.get_text(separator="|", strip=True)
                            # Skip nav/footer elements
                            if any(x in text for x in ["Directory", "Newsletter", "Matching", "Library", "School"]):
                                continue
                            parts = [p.strip() for p in text.split("|")]
                            if len(parts) >= 2 and re.match(r"^[A-Z][a-z]+ (?:[A-Z]\.? )?[A-Z][a-z]+$", parts[0]):
                                return parts[0]

        except requests.RequestException:
            logger.debug("Could not fetch YC page for %s", slug)
        return ""

    @staticmethod
    def _extract_founder_name(text: str) -> str:
        """Try to extract founder/CEO name from page text."""
        # Common false positives to reject
        false_positives = {
            "san francisco", "new york", "los angeles", "palo alto", "mountain view",
            "tel aviv", "all rights", "privacy policy", "terms of", "learn more",
            "read more", "sign up", "log in", "get started", "start free",
            "active founders", "our team", "about us", "contact us",
        }

        patterns = [
            r"(?:founded by|co-founded by)\s+([A-Z][a-z]+ (?:[A-Z]\.? )?[A-Z][a-z]+)",
            r"([A-Z][a-z]+ (?:[A-Z]\.? )?[A-Z][a-z]+)\s*,\s*(?:Founder|CEO|Co-founder|CTO)\b",
        ]
        for pattern in patterns:
            match = re.search(pattern, text)
            if match:
                name = match.group(1).strip()
                if len(name) < 40 and name.lower() not in false_positives:
                    return name
        return ""

    @staticmethod
    def _detect_hiring(text: str) -> bool:
        """Detect if the company website indicates active hiring."""
        text_lower = text.lower()
        return any(kw in text_lower for kw in HIRING_KEYWORDS)

    @staticmethod
    def _extract_text(soup: BeautifulSoup) -> str:
        """Extract visible text from a page."""
        # Remove script and style elements
        for element in soup(["script", "style", "nav", "footer", "header"]):
            element.decompose()

        text = soup.get_text(separator=" ", strip=True)
        # Collapse whitespace
        text = re.sub(r"\s+", " ", text)
        return text[:5000]  # Limit to prevent huge texts

    @staticmethod
    def _extract_meta_description(soup: BeautifulSoup) -> str:
        """Extract meta description or og:description."""
        # Try og:description first
        og = soup.find("meta", property="og:description")
        if og and og.get("content"):
            return og["content"].strip()

        # Try standard meta description
        meta = soup.find("meta", attrs={"name": "description"})
        if meta and meta.get("content"):
            return meta["content"].strip()

        return ""

    @staticmethod
    def _extract_mission(text: str, meta_desc: str) -> str:
        """Extract a mission-like statement from text."""
        # Use meta description as mission if available
        if meta_desc:
            return meta_desc

        # Try to find sentences with mission-like keywords
        sentences = re.split(r"[.!?]+", text)
        mission_keywords = ["mission", "vision", "believe", "help", "empower", "enable", "build"]
        for sentence in sentences[:20]:
            sentence = sentence.strip()
            if any(kw in sentence.lower() for kw in mission_keywords) and 10 < len(sentence) < 300:
                return sentence

        return ""

    @staticmethod
    def _extract_product_description(text: str) -> str:
        """Extract a product description from the first meaningful paragraphs."""
        sentences = re.split(r"[.!?]+", text)
        meaningful = []
        for sentence in sentences[:15]:
            sentence = sentence.strip()
            if len(sentence) > 30:
                meaningful.append(sentence)
                if len(meaningful) >= 3:
                    break
        return ". ".join(meaningful) + "." if meaningful else ""

    @staticmethod
    def _extract_keywords(text: str) -> str:
        """Find tech keywords mentioned in the text."""
        text_lower = text.lower()
        found = [kw for kw in TECH_KEYWORDS if kw in text_lower]
        return ", ".join(found[:10])  # Limit to 10 keywords

    @staticmethod
    def _build_rag_text(name: str, meta_desc: str, mission: str,
                        product_desc: str, keywords: str, raw_text: str) -> str:
        """Build a consolidated RAG text for deeper email personalization."""
        parts = [f"Company: {name}"]
        if meta_desc:
            parts.append(f"Description: {meta_desc}")
        if mission and mission != meta_desc:
            parts.append(f"Mission: {mission}")
        if product_desc and product_desc != meta_desc:
            parts.append(f"Product: {product_desc[:300]}")
        if keywords:
            parts.append(f"Tech: {keywords}")

        # Extract unique value propositions from raw text
        sentences = re.split(r"[.!?]+", raw_text)
        value_keywords = ["platform", "solution", "product", "tool", "service",
                          "helps", "enables", "powers", "automates", "simplifies"]
        value_sentences = []
        for sentence in sentences[:30]:
            sentence = sentence.strip()
            if (30 < len(sentence) < 200
                    and any(kw in sentence.lower() for kw in value_keywords)
                    and sentence not in value_sentences):
                value_sentences.append(sentence)
                if len(value_sentences) >= 3:
                    break
        if value_sentences:
            parts.append("Key details: " + ". ".join(value_sentences))

        return "\n".join(parts)[:1000]  # Cap at 1000 chars

