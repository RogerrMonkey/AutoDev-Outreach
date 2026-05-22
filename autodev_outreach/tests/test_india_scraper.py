import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import requests as requests_lib

from autodev_outreach.core.config import Config
from autodev_outreach.scrapers.india import IndiaScraper, CURATED_COMPANIES
from autodev_outreach.core.database import OutreachDB


SAMPLE_LISTING_HTML = """
<html><body>
<a href="/buzz/startup-alpha-raises-10m/">Startup Alpha Funding</a>
<a href="/buzz/startup-beta-series-a/">Startup Beta Series A</a>
<a href="/buzz/tag/funding/">Funding Tag</a>
</body></html>
"""

SAMPLE_ARTICLE_HTML = """
<html>
<head><meta name="description" content="Startup Alpha is an AI platform."></head>
<body>
<p>Startup Alpha has raised $10M in Series A funding led by Sequoia.</p>
<a href="https://startupalpha.com/product">Visit</a>
<a href="https://twitter.com/startupalpha">Twitter</a>
</body></html>
"""

SAMPLE_ARTICLE_NO_COMPANY = """
<html><body>
<p>The VC landscape in India is evolving rapidly with new funds launching.</p>
</body></html>
"""

SAMPLE_WELLFOUND_LISTING = """
<html><body>
<a href="/company/testcorp">TestCorp</a>
<a href="/company/devtools-inc">DevTools Inc</a>
</body></html>
"""

SAMPLE_WELLFOUND_PROFILE = """
<html>
<head><meta name="description" content="TestCorp builds developer tools."></head>
<body>
<h1>TestCorp</h1>
<a href="https://testcorp.io/about">Website</a>
</body></html>
"""


class TestIndiaScraper(unittest.TestCase):
    def setUp(self):
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        self.db = OutreachDB(self.db_path)
        self.config = Config()
        self.config.scraper_min_delay = 0
        self.config.scraper_max_delay = 0
        self.scraper = IndiaScraper(self.config, self.db)

    def tearDown(self):
        self.db.close()
        os.close(self.db_fd)
        try:
            os.unlink(self.db_path)
        except PermissionError:
            pass

    def _mock_get(self, responses):
        """Replace scraper session.get with a mock returning given responses."""
        mock_get = MagicMock(side_effect=responses)
        self.scraper.session.get = mock_get
        return mock_get

    def _resp(self, html, status=200):
        r = MagicMock()
        r.status_code = status
        r.text = html
        return r

    def test_curated_companies_not_empty(self):
        """Curated list should have a meaningful number of companies."""
        self.assertGreater(len(CURATED_COMPANIES), 20)

    def test_add_curated_companies(self):
        """Test adding curated companies to DB."""
        added = self.scraper._add_curated_companies(5)
        self.assertEqual(added, 5)

    def test_add_curated_companies_deduplicates(self):
        """Adding curated companies twice should not create duplicates."""
        big_limit = len(CURATED_COMPANIES) + 10
        self.scraper._add_curated_companies(big_limit)
        second_run = self.scraper._add_curated_companies(big_limit)
        self.assertEqual(second_run, 0)

    def test_add_curated_respects_limit(self):
        """Should not exceed the limit."""
        added = self.scraper._add_curated_companies(3)
        self.assertLessEqual(added, 3)

    def test_extract_company_from_article(self):
        """Test extracting company data from a funding article."""
        self._mock_get([self._resp(SAMPLE_ARTICLE_HTML)])
        result = self.scraper._extract_company_from_article("https://inc42.com/buzz/article/")
        self.assertIsNotNone(result)
        self.assertEqual(result["name"], "Startup Alpha")
        self.assertEqual(result["website"], "https://startupalpha.com")

    def test_extract_company_no_match(self):
        """Test that articles without company names return None."""
        self._mock_get([self._resp(SAMPLE_ARTICLE_NO_COMPANY)])
        result = self.scraper._extract_company_from_article("https://inc42.com/buzz/landscape/")
        self.assertIsNone(result)

    def test_extract_company_http_error(self):
        """Test that HTTP errors return None gracefully."""
        self._mock_get([self._resp("", status=404)])
        result = self.scraper._extract_company_from_article("https://inc42.com/missing/")
        self.assertIsNone(result)

    def test_scrape_funding_source(self):
        """Test scraping a funding source."""
        self._mock_get([self._resp(SAMPLE_LISTING_HTML)] + [self._resp(SAMPLE_ARTICLE_HTML)] * 20)
        added = self.scraper._scrape_funding_source("inc42", "https://inc42.com/buzz/tag/funding/", 5)
        self.assertGreaterEqual(added, 0)

    def test_scrape_respects_max(self):
        """Test that max_companies limit is respected (curated only)."""
        added = self.scraper.scrape(max_companies=3)
        self.assertLessEqual(added, 3)

    def test_scrape_handles_fetch_error(self):
        """Test that fetch errors in funding sources are handled gracefully."""
        # First add 0 curated (already full), then network fails
        self.scraper._add_curated_companies = MagicMock(return_value=0)
        self._mock_get([requests_lib.RequestException("Connection failed")] * 20)
        added = self.scraper.scrape(max_companies=5)
        self.assertGreaterEqual(added, 0)

    def test_default_location_india(self):
        """Test that extracted companies have India as default location."""
        self._mock_get([self._resp(SAMPLE_ARTICLE_HTML)])
        result = self.scraper._extract_company_from_article("https://inc42.com/buzz/article/")
        self.assertIsNotNone(result)
        self.assertEqual(result["location"], "India")

    def test_extract_wellfound_company(self):
        """Test extracting company from Wellfound profile page."""
        self._mock_get([self._resp(SAMPLE_WELLFOUND_PROFILE)])
        result = self.scraper._extract_wellfound_company("https://wellfound.com/company/testcorp")
        self.assertIsNotNone(result)
        self.assertEqual(result["name"], "TestCorp")
        self.assertEqual(result["website"], "https://testcorp.io")

    def test_extract_wellfound_company_no_website(self):
        """Companies without external websites should return None."""
        html = "<html><body><h1>SomeCompany</h1></body></html>"
        self._mock_get([self._resp(html)])
        result = self.scraper._extract_wellfound_company("https://wellfound.com/company/some")
        self.assertIsNone(result)

    def test_scrape_wellfound(self):
        """Test scraping a Wellfound location page."""
        self._mock_get(
            [self._resp(SAMPLE_WELLFOUND_LISTING)]
            + [self._resp(SAMPLE_WELLFOUND_PROFILE)] * 5
        )
        added = self.scraper._scrape_wellfound("https://wellfound.com/location/india", 5)
        self.assertGreaterEqual(added, 0)

    def test_curated_companies_have_required_fields(self):
        """Every curated company must have name, website, industry, description."""
        for c in CURATED_COMPANIES:
            self.assertTrue(c["name"], f"Missing name: {c}")
            self.assertTrue(c["website"], f"Missing website: {c}")
            self.assertTrue(c["industry"], f"Missing industry: {c}")
            self.assertTrue(c["description"], f"Missing description: {c}")
            self.assertTrue(c["website"].startswith("https://"), f"Website must use HTTPS: {c['website']}")


if __name__ == "__main__":
    unittest.main()

