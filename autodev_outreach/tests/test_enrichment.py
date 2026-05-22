import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from autodev_outreach.core.config import Config
from autodev_outreach.pipeline.enricher import WebsiteEnricher
from autodev_outreach.core.database import OutreachDB

SAMPLE_HTML = """
<html>
<head>
    <meta property="og:description" content="AI platform for developer productivity">
    <meta name="description" content="DevFlow helps developers ship faster">
</head>
<body>
    <nav>Navigation stuff</nav>
    <h1>Welcome to DevFlow</h1>
    <p>Our mission is to help developers build and ship software 10x faster.</p>
    <p>DevFlow is an AI-powered platform that automates code review, testing, and deployment for modern engineering teams.</p>
    <p>Built with React, Python, and Kubernetes for enterprise scale.</p>
    <script>var x = 1;</script>
    <footer>Copyright 2026</footer>
</body>
</html>
"""

EMPTY_HTML = "<html><body></body></html>"


class TestWebsiteEnricher(unittest.TestCase):
    def setUp(self):
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        self.db = OutreachDB(self.db_path)
        self.config = Config()
        self.config.enrichment_timeout = 5
        self.config.enrichment_pages = ["/", "/about"]
        self.enricher = WebsiteEnricher(self.config, self.db)

    def tearDown(self):
        self.db.close()
        os.close(self.db_fd)
        try:
            os.unlink(self.db_path)
        except PermissionError:
            pass

    @patch.object(WebsiteEnricher, "_fetch_page")
    def test_enrich_extracts_data(self, mock_fetch):
        mock_fetch.return_value = SAMPLE_HTML
        cid = self.db.add_company("DevFlow", "https://devflow.io", "desc", "SaaS")
        company = self.db.get_company_by_website("https://devflow.io")

        result = self.enricher.enrich(company)
        self.assertTrue(result)

        updated = self.db.get_company_by_website("https://devflow.io")
        self.assertIn("developer productivity", updated["product_description"])
        self.assertTrue(len(updated["keywords"]) > 0)

    @patch.object(WebsiteEnricher, "_fetch_page")
    def test_enrich_handles_empty_pages(self, mock_fetch):
        mock_fetch.return_value = None
        cid = self.db.add_company("Empty", "https://empty.com", "desc", "")
        company = self.db.get_company_by_website("https://empty.com")

        result = self.enricher.enrich(company)
        self.assertFalse(result)

    @patch.object(WebsiteEnricher, "_fetch_page")
    def test_enrich_all(self, mock_fetch):
        mock_fetch.return_value = SAMPLE_HTML
        self.db.add_company("A", "https://a.com", "desc", "")
        self.db.add_company("B", "https://b.com", "desc", "")
        count = self.enricher.enrich_all()
        self.assertEqual(count, 2)

    def test_extract_meta_description(self):
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(SAMPLE_HTML, "lxml")
        desc = WebsiteEnricher._extract_meta_description(soup)
        self.assertEqual(desc, "AI platform for developer productivity")

    def test_extract_keywords(self):
        text = "We build with React and Python on Kubernetes infrastructure"
        keywords = WebsiteEnricher._extract_keywords(text)
        self.assertIn("react", keywords)
        self.assertIn("python", keywords)
        self.assertIn("kubernetes", keywords)

    def test_extract_text_strips_scripts(self):
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(SAMPLE_HTML, "lxml")
        text = WebsiteEnricher._extract_text(soup)
        self.assertNotIn("var x", text)
        self.assertIn("DevFlow", text)

    def test_detect_hiring(self):
        text = "Join our team! We're hiring senior engineers."
        self.assertTrue(WebsiteEnricher._detect_hiring(text))
        self.assertFalse(WebsiteEnricher._detect_hiring("Just a normal page"))

    def test_extract_founder_name(self):
        text = "DevFlow was founded by Alice Smith and is growing fast."
        name = WebsiteEnricher._extract_founder_name(text)
        self.assertEqual(name, "Alice Smith")

    def test_extract_founder_name_ceo_pattern(self):
        text = "John Doe, CEO of the company, said it was a great year."
        name = WebsiteEnricher._extract_founder_name(text)
        self.assertEqual(name, "John Doe")

    def test_extract_founder_name_no_match(self):
        text = "This is just a normal product description page."
        name = WebsiteEnricher._extract_founder_name(text)
        self.assertEqual(name, "")


if __name__ == "__main__":
    unittest.main()

