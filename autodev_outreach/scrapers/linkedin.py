"""Scrape tech companies from LinkedIn's public company pages.

LinkedIn aggressively blocks scraping, so this module primarily uses a
curated list of tech companies with active LinkedIn presences. When possible,
it also scrapes LinkedIn's public company directory pages.
"""

import logging
import random
import time
from typing import Any
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from autodev_outreach.core.config import Config
from autodev_outreach.core.database import OutreachDB

logger = logging.getLogger(__name__)

# LinkedIn public company directory pages (no auth required)
LINKEDIN_SEARCH_URLS = [
    "https://www.linkedin.com/company-beta/search?keywords=startup+hiring+engineer",
]

# Curated list of notable tech companies found via LinkedIn â€” these have
# active engineering teams and public job postings
CURATED_LINKEDIN = [
    {"name": "Stripe", "website": "https://stripe.com", "industry": "Fintech", "description": "Financial infrastructure platform powering payments for internet businesses"},
    {"name": "Figma", "website": "https://figma.com", "industry": "Design Tools", "description": "Collaborative interface design tool used by millions of designers and developers"},
    {"name": "Notion", "website": "https://notion.so", "industry": "SaaS", "description": "All-in-one workspace for notes, docs, project management, and collaboration"},
    {"name": "Airtable", "website": "https://airtable.com", "industry": "SaaS", "description": "Low-code platform for building collaborative apps and workflows"},
    {"name": "Retool", "website": "https://retool.com", "industry": "Developer Tools", "description": "Platform for building internal tools and business applications quickly"},
    {"name": "Temporal", "website": "https://temporal.io", "industry": "Developer Tools", "description": "Open source durable execution platform for building reliable distributed systems"},
    {"name": "Datadog", "website": "https://datadoghq.com", "industry": "Observability", "description": "Cloud monitoring and security platform for modern infrastructure and applications"},
    {"name": "HashiCorp", "website": "https://hashicorp.com", "industry": "Cloud Infrastructure", "description": "Infrastructure automation software including Terraform, Vault, and Consul"},
    {"name": "Snyk", "website": "https://snyk.io", "industry": "Security", "description": "Developer-first security platform for finding and fixing vulnerabilities in code"},
    {"name": "Grafana Labs", "website": "https://grafana.com", "industry": "Observability", "description": "Open source analytics and monitoring platform with Grafana, Loki, and Tempo"},
    {"name": "Sentry", "website": "https://sentry.io", "industry": "Developer Tools", "description": "Application monitoring and error tracking platform for developers"},
    {"name": "Cloudflare", "website": "https://cloudflare.com", "industry": "Cloud Infrastructure", "description": "Web performance and security company providing CDN, DNS, and DDoS protection"},
    {"name": "Twilio", "website": "https://twilio.com", "industry": "Developer Tools", "description": "Cloud communications platform for voice, messaging, and video APIs"},
    {"name": "PlanetScale", "website": "https://planetscale.com", "industry": "Database", "description": "Serverless MySQL-compatible database platform built on Vitess"},
    {"name": "Prisma", "website": "https://prisma.io", "industry": "Developer Tools", "description": "Next-generation ORM for Node.js and TypeScript with intuitive data modeling"},
    {"name": "Contentful", "website": "https://contentful.com", "industry": "SaaS", "description": "Composable content platform powering digital experiences at scale"},
    {"name": "Stytch", "website": "https://stytch.com", "industry": "Developer Tools", "description": "Authentication infrastructure platform with passwordless and session management"},
    {"name": "LaunchDarkly", "website": "https://launchdarkly.com", "industry": "Developer Tools", "description": "Feature management platform for controlled software delivery and experimentation"},
    {"name": "Cockroach Labs", "website": "https://cockroachlabs.com", "industry": "Database", "description": "Cloud-native distributed SQL database built for scalability and resilience"},
    {"name": "Mux", "website": "https://mux.com", "industry": "Developer Tools", "description": "Video infrastructure platform with APIs for streaming and video analytics"},
    {"name": "Sourcegraph", "website": "https://sourcegraph.com", "industry": "Developer Tools", "description": "Code intelligence platform with universal code search and AI coding assistant"},
    {"name": "Loom", "website": "https://loom.com", "industry": "SaaS", "description": "Video messaging platform for quick screen recordings and async communication"},
    {"name": "Zapier", "website": "https://zapier.com", "industry": "SaaS", "description": "Automation platform connecting web apps with no-code workflow builder"},
    {"name": "Webflow", "website": "https://webflow.com", "industry": "Design Tools", "description": "Visual web development platform for building responsive websites without code"},
    {"name": "Sanity", "website": "https://sanity.io", "industry": "Developer Tools", "description": "Structured content platform with real-time collaboration and customizable studio"},
    {"name": "Hasura", "website": "https://hasura.io", "industry": "Developer Tools", "description": "Instant GraphQL and REST APIs on your data sources with fine-grained access control"},
    {"name": "Appsmith", "website": "https://appsmith.com", "industry": "Developer Tools", "description": "Open source platform for building internal tools with drag-and-drop UI builder"},
    {"name": "PostHog", "website": "https://posthog.com", "industry": "Analytics", "description": "Open source product analytics, session recording, and feature flag platform"},
    {"name": "Amplitude", "website": "https://amplitude.com", "industry": "Analytics", "description": "Digital analytics platform for understanding user behavior and product growth"},
    {"name": "Segment", "website": "https://segment.com", "industry": "Data/Analytics", "description": "Customer data platform for collecting, cleaning, and routing event data"},
    {"name": "dbt Labs", "website": "https://getdbt.com", "industry": "Data/Analytics", "description": "Analytics engineering platform enabling data teams to transform data in warehouses"},
    {"name": "Airbyte", "website": "https://airbyte.com", "industry": "Data/Analytics", "description": "Open source data integration platform with 300+ connectors for ELT pipelines"},
    {"name": "Fivetran", "website": "https://fivetran.com", "industry": "Data/Analytics", "description": "Automated data integration platform for cloud data warehouses"},
    {"name": "Census", "website": "https://getcensus.com", "industry": "Data/Analytics", "description": "Reverse ETL platform syncing data from warehouses to business tools"},
    {"name": "Rudderstack", "website": "https://rudderstack.com", "industry": "Data/Analytics", "description": "Open source customer data platform for real-time event streaming"},
    {"name": "Dagster", "website": "https://dagster.io", "industry": "Data/Analytics", "description": "Open source data orchestration platform for ML, analytics, and ETL pipelines"},
    {"name": "Prefect", "website": "https://prefect.io", "industry": "Data/Analytics", "description": "Modern workflow orchestration for data engineering and ML pipelines"},
    {"name": "Kong", "website": "https://konghq.com", "industry": "Cloud Infrastructure", "description": "Cloud connectivity platform with API gateway, service mesh, and ingress"},
    {"name": "Coder", "website": "https://coder.com", "industry": "Developer Tools", "description": "Platform for provisioning self-hosted remote development environments"},
    {"name": "GitPod", "website": "https://gitpod.io", "industry": "Developer Tools", "description": "Cloud development environments that spin up ready-to-code workspaces instantly"},
    # â”€â”€ Expanded list (non-YC tech employers active on LinkedIn) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    {"name": "Atlassian", "website": "https://atlassian.com", "industry": "SaaS", "description": "Productivity software (Jira, Confluence, Trello) for engineering teams"},
    {"name": "Auth0", "website": "https://auth0.com", "industry": "Developer Tools", "description": "Identity and access management as a service"},
    {"name": "Okta", "website": "https://okta.com", "industry": "Security", "description": "Workforce and customer identity platform"},
    {"name": "JFrog", "website": "https://jfrog.com", "industry": "Developer Tools", "description": "DevOps platform for binary management and software delivery"},
    {"name": "Buildkite", "website": "https://buildkite.com", "industry": "Developer Tools", "description": "Hybrid CI/CD platform for high-scale engineering teams"},
    {"name": "CircleCI", "website": "https://circleci.com", "industry": "Developer Tools", "description": "Continuous integration and delivery platform"},
    {"name": "Snowflake", "website": "https://snowflake.com", "industry": "Data Cloud", "description": "Cloud data platform for analytics and data sharing"},
    {"name": "Databricks", "website": "https://databricks.com", "industry": "Data/AI", "description": "Lakehouse platform for data engineering, analytics, and ML"},
    {"name": "Confluent", "website": "https://confluent.io", "industry": "Data Streaming", "description": "Apache Kafka platform for real-time data streaming"},
    {"name": "MongoDB", "website": "https://mongodb.com", "industry": "Database", "description": "Document database platform with Atlas managed cloud service"},
    {"name": "Elastic", "website": "https://elastic.co", "industry": "Search/Observability", "description": "Search, observability, and security on the Elastic Stack"},
    {"name": "Redis", "website": "https://redis.com", "industry": "Database", "description": "Real-time data platform built on Redis"},
    {"name": "Scylla", "website": "https://scylladb.com", "industry": "Database", "description": "High-performance NoSQL database compatible with Cassandra and DynamoDB"},
    {"name": "Yugabyte", "website": "https://yugabyte.com", "industry": "Database", "description": "Distributed SQL database for cloud-native applications"},
    {"name": "Couchbase", "website": "https://couchbase.com", "industry": "Database", "description": "Distributed NoSQL cloud database for modern apps"},
    {"name": "InfluxData", "website": "https://influxdata.com", "industry": "Database", "description": "Time-series database platform (InfluxDB)"},
    {"name": "Aiven", "website": "https://aiven.io", "industry": "Cloud Infrastructure", "description": "Managed open-source data platforms across clouds"},
    {"name": "Akamai", "website": "https://akamai.com", "industry": "Cloud Infrastructure", "description": "Edge cloud, CDN, and security services"},
    {"name": "Fastly", "website": "https://fastly.com", "industry": "Cloud Infrastructure", "description": "Edge cloud platform for fast, secure, scalable web apps"},
    {"name": "DigitalOcean", "website": "https://digitalocean.com", "industry": "Cloud Infrastructure", "description": "Developer-friendly cloud platform"},
    {"name": "Linode (Akamai)", "website": "https://linode.com", "industry": "Cloud Infrastructure", "description": "Cloud hosting provider focused on developers"},
    {"name": "Gitlab", "website": "https://gitlab.com", "industry": "Developer Tools", "description": "DevOps platform with end-to-end CI/CD and source control"},
    {"name": "JetBrains", "website": "https://jetbrains.com", "industry": "Developer Tools", "description": "IDEs and developer productivity tools (IntelliJ, PyCharm, Kotlin)"},
    {"name": "Canonical", "website": "https://canonical.com", "industry": "Developer Tools", "description": "Publisher of Ubuntu and provider of open-source platform support"},
    {"name": "Red Hat", "website": "https://redhat.com", "industry": "Developer Tools", "description": "Enterprise open-source software including OpenShift and RHEL"},
    {"name": "MariaDB", "website": "https://mariadb.com", "industry": "Database", "description": "Open-source relational database and SkySQL cloud"},
    {"name": "Percona", "website": "https://percona.com", "industry": "Database", "description": "Open-source database support and tooling"},
    {"name": "Tigris Data", "website": "https://tigrisdata.com", "industry": "Database", "description": "Globally distributed S3-compatible object storage and database"},
    {"name": "Crunchy Data", "website": "https://crunchydata.com", "industry": "Database", "description": "Trusted Postgres platform for production deployments"},
    {"name": "Timescale", "website": "https://timescale.com", "industry": "Database", "description": "Postgres-based time-series database for analytics and IoT"},
    {"name": "Auth.js", "website": "https://authjs.dev", "industry": "Developer Tools", "description": "Open-source authentication for the web"},
    {"name": "Supertokens", "website": "https://supertokens.com", "industry": "Developer Tools", "description": "Open-source authentication SDK for web and mobile"},
    {"name": "Plaid", "website": "https://plaid.com", "industry": "Fintech", "description": "Financial connectivity APIs for fintech apps"},
    {"name": "Brex", "website": "https://brex.com", "industry": "Fintech", "description": "Corporate cards and spend management for businesses"},
    {"name": "Ramp", "website": "https://ramp.com", "industry": "Fintech", "description": "Corporate card and finance automation platform"},
    {"name": "Mercury", "website": "https://mercury.com", "industry": "Fintech", "description": "Banking platform built for startups"},
    {"name": "Modern Treasury", "website": "https://moderntreasury.com", "industry": "Fintech", "description": "Payment operations platform with bank APIs"},
    {"name": "Nium", "website": "https://nium.com", "industry": "Fintech", "description": "Global payments infrastructure and embedded finance"},
    {"name": "Wise", "website": "https://wise.com", "industry": "Fintech", "description": "International money transfer and multi-currency accounts"},
    {"name": "Klarna", "website": "https://klarna.com", "industry": "Fintech", "description": "Payments and shopping app with BNPL"},
    {"name": "Revolut", "website": "https://revolut.com", "industry": "Fintech", "description": "Global financial super-app for personal and business banking"},
    {"name": "Monzo", "website": "https://monzo.com", "industry": "Fintech", "description": "UK digital bank with mobile-first banking"},
    {"name": "N26", "website": "https://n26.com", "industry": "Fintech", "description": "European mobile bank with smart spending features"},
    {"name": "Bolt", "website": "https://bolt.com", "industry": "E-commerce", "description": "Checkout and payments platform for retailers"},
    {"name": "Shopify", "website": "https://shopify.com", "industry": "E-commerce", "description": "Commerce platform powering retail businesses online and offline"},
    {"name": "Shopline", "website": "https://shopline.com", "industry": "E-commerce", "description": "Asia-focused commerce platform for retailers"},
    {"name": "Klaviyo", "website": "https://klaviyo.com", "industry": "MarTech", "description": "Email and SMS marketing automation for e-commerce brands"},
    {"name": "Customer.io", "website": "https://customer.io", "industry": "MarTech", "description": "Behavioural marketing automation platform"},
    {"name": "Iterable", "website": "https://iterable.com", "industry": "MarTech", "description": "Cross-channel marketing platform for growth teams"},
    {"name": "Branch", "website": "https://branch.io", "industry": "MarTech", "description": "Mobile linking and attribution platform"},
    {"name": "Adjust", "website": "https://adjust.com", "industry": "MarTech", "description": "Mobile measurement, attribution, and fraud prevention"},
    {"name": "AppsFlyer", "website": "https://appsflyer.com", "industry": "MarTech", "description": "Mobile attribution and marketing analytics platform"},
    {"name": "OneSignal", "website": "https://onesignal.com", "industry": "MarTech", "description": "Push, email, and in-app messaging platform"},
    {"name": "Pusher", "website": "https://pusher.com", "industry": "Developer Tools", "description": "Realtime APIs for messaging, presence, and notifications"},
    {"name": "Ably", "website": "https://ably.com", "industry": "Developer Tools", "description": "Realtime messaging and pub/sub APIs at scale"},
    {"name": "Daily", "website": "https://daily.co", "industry": "Developer Tools", "description": "Realtime video and audio APIs for embedding calls"},
    {"name": "Stream", "website": "https://getstream.io", "industry": "Developer Tools", "description": "Activity feed and chat APIs for apps"},
    {"name": "Sendbird", "website": "https://sendbird.com", "industry": "Developer Tools", "description": "Chat, voice, and video APIs for in-app messaging"},
    {"name": "Algolia", "website": "https://algolia.com", "industry": "Search", "description": "Hosted search-as-a-service API platform"},
    {"name": "Typesense", "website": "https://typesense.org", "industry": "Search", "description": "Open-source search engine alternative to Algolia"},
    {"name": "Meilisearch", "website": "https://meilisearch.com", "industry": "Search", "description": "Open-source full-text search engine for developers"},
]


class LinkedInScraper:
    """Scrape tech companies sourced from LinkedIn public pages."""

    def __init__(self, config: Config, db: OutreachDB):
        self.config = config
        self.db = db
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": config.scraper_user_agent,
        })

    def scrape(self, max_companies: int = 0) -> int:
        """Scrape companies from LinkedIn sources. Returns new companies added."""
        if max_companies <= 0:
            max_companies = self.config.scraper_max_companies

        logger.info("Starting LinkedIn scrape (max %d)", max_companies)
        added = 0

        # Strategy 1: Add curated companies (fast, reliable)
        curated_count = self._add_curated_companies(max_companies - added)
        added += curated_count
        logger.info("Curated LinkedIn companies: %d new", curated_count)

        if added >= max_companies:
            logger.info("LinkedIn scrape complete: %d new companies", added)
            return added

        # Strategy 2: Try to scrape LinkedIn public pages
        for search_url in LINKEDIN_SEARCH_URLS:
            if added >= max_companies:
                break
            count = self._scrape_public_page(search_url, max_companies - added)
            added += count

        logger.info("LinkedIn scrape complete: %d new companies", added)
        return added

    def _add_curated_companies(self, limit: int) -> int:
        """Add companies from the curated LinkedIn list."""
        added = 0
        shuffled = CURATED_LINKEDIN.copy()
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

    def _scrape_public_page(self, url: str, limit: int) -> int:
        """Try to scrape a LinkedIn public page for company listings."""
        logger.info("Trying LinkedIn public page: %s", url)
        try:
            resp = self.session.get(url, timeout=15, allow_redirects=True)
            # LinkedIn usually returns 999 or redirects to login for scrapers
            if resp.status_code not in (200, 301, 302):
                logger.warning("LinkedIn returned status %d â€” likely blocked", resp.status_code)
                return 0
        except requests.RequestException:
            logger.debug("Failed to fetch LinkedIn page: %s", url)
            return 0

        soup = BeautifulSoup(resp.text, "lxml")
        added = 0

        # Look for company profile links (linkedin.com/company/slug)
        for a_tag in soup.find_all("a", href=True):
            if added >= limit:
                break
            href = a_tag["href"]
            full_url = urljoin(url, href)
            parsed = urlparse(full_url)

            if "/company/" in parsed.path and "linkedin.com" in parsed.netloc:
                company_data = self._extract_from_company_page(full_url)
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

    def _extract_from_company_page(self, linkedin_url: str) -> dict[str, Any] | None:
        """Extract company data from a LinkedIn company page."""
        try:
            resp = self.session.get(linkedin_url, timeout=10)
            if resp.status_code != 200:
                return None
        except requests.RequestException:
            return None

        soup = BeautifulSoup(resp.text, "lxml")

        # Company name from the page
        name = ""
        h1 = soup.find("h1")
        if h1:
            name = h1.get_text(strip=True)
        if not name or len(name) < 2:
            return None

        # Find the company's actual website (not linkedin.com)
        website = ""
        for a_tag in soup.find_all("a", href=True):
            href = a_tag["href"]
            if href.startswith("http") and "linkedin.com" not in href:
                parsed = urlparse(href)
                if parsed.netloc and "." in parsed.netloc:
                    if not any(
                        s in parsed.netloc
                        for s in [
                            "twitter.com", "facebook.com", "instagram.com",
                            "github.com", "youtube.com", "crunchbase.com",
                            "x.com",
                        ]
                    ):
                        website = f"{parsed.scheme}://{parsed.netloc}".lower()
                        break

        if not website:
            return None

        # Description from meta tag
        desc = ""
        meta = soup.find("meta", attrs={"name": "description"})
        if meta and meta.get("content"):
            desc = meta["content"][:500]

        return {"name": name, "website": website, "description": desc}

