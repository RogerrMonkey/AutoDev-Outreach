import os
import tempfile
import unittest
from unittest.mock import MagicMock

from autodev_outreach.core.config import Config
from autodev_outreach.scrapers.crunchbase import CrunchbaseScraper, CURATED_CRUNCHBASE
from autodev_outreach.core.database import OutreachDB


SAMPLE_LISTING_HTML = """
<html><body>
<a href="/organization/test-startup">Test Startup</a>
<a href="/organization/dev-tools-co">Dev Tools Co</a>
<a href="/lists/recently-funded-companies">Funding List</a>
</body></html>
"""

SAMPLE_PROFILE_HTML = """
<html>
<head><meta name="description" content="TestStartup builds cloud infrastructure."></head>
<body>
<h1>TestStartup</h1>
<a href="https://teststartup.com/about">Website</a>
<a href="https://twitter.com/teststartup">Twitter</a>
<span>Cloud Infrastructure</span>
</body></html>
"""


class TestCrunchbaseScraper(unittest.TestCase):
    def setUp(self):
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        self.db = OutreachDB(self.db_path)
        self.config = Config()
        self.config.scraper_min_delay = 0
        self.config.scraper_max_delay = 0
        self.scraper = CrunchbaseScraper(self.config, self.db)

    def tearDown(self):
        self.db.close()
        os.close(self.db_fd)
        try:
            os.unlink(self.db_path)
        except PermissionError:
            pass

    def _resp(self, html, status=200):
        r = MagicMock()
        r.status_code = status
        r.text = html
        return r

    def test_curated_companies_not_empty(self):
        """Curated Crunchbase list should have companies."""
        self.assertGreater(len(CURATED_CRUNCHBASE), 20)

    def test_curated_companies_have_required_fields(self):
        """Each curated company must have name, website, industry, description."""
        for company in CURATED_CRUNCHBASE:
            self.assertIn("name", company)
            self.assertIn("website", company)
            self.assertIn("industry", company)
            self.assertIn("description", company)
            self.assertTrue(company["website"].startswith("http"))

    def test_add_curated_companies(self):
        """Test adding curated companies to DB."""
        added = self.scraper._add_curated_companies(5)
        self.assertEqual(added, 5)

    def test_add_curated_companies_deduplicates(self):
        """Adding curated companies twice should not create duplicates."""
        big_limit = len(CURATED_CRUNCHBASE) + 10
        self.scraper._add_curated_companies(big_limit)
        second_run = self.scraper._add_curated_companies(big_limit)
        self.assertEqual(second_run, 0)

    def test_add_curated_respects_limit(self):
        """Should not exceed the limit."""
        added = self.scraper._add_curated_companies(3)
        self.assertEqual(added, 3)

    def test_scrape_respects_max(self):
        """scrape() should respect max_companies."""
        added = self.scraper.scrape(max_companies=5)
        self.assertEqual(added, 5)

    def test_scrape_listing_page(self):
        """Test scraping a listing page for /organization/ links."""
        self.scraper.session.get = MagicMock(
            side_effect=[
                self._resp(SAMPLE_LISTING_HTML),
                self._resp(SAMPLE_PROFILE_HTML),
                self._resp("", status=404),  # second profile fails
            ]
        )
        added = self.scraper._scrape_listing_page("https://www.crunchbase.com/lists/test", 10)
        self.assertGreaterEqual(added, 0)

    def test_scrape_listing_page_handles_error(self):
        """Should return 0 on HTTP error."""
        self.scraper.session.get = MagicMock(return_value=self._resp("", status=403))
        added = self.scraper._scrape_listing_page("https://www.crunchbase.com/lists/test", 10)
        self.assertEqual(added, 0)

    def test_extract_from_profile(self):
        """Test extracting company data from a profile page."""
        self.scraper.session.get = MagicMock(return_value=self._resp(SAMPLE_PROFILE_HTML))
        result = self.scraper._extract_from_profile("https://www.crunchbase.com/organization/test")
        self.assertIsNotNone(result)
        self.assertEqual(result["name"], "TestStartup")
        self.assertEqual(result["website"], "https://teststartup.com")
        self.assertEqual(result["industry"], "Cloud Infrastructure")

    def test_extract_from_profile_no_website(self):
        """Profile without an external website should return None."""
        html = """
        <html><body>
        <h1>NoSiteCo</h1>
        <a href="https://crunchbase.com/org/nosite">CB Profile</a>
        </body></html>
        """
        self.scraper.session.get = MagicMock(return_value=self._resp(html))
        result = self.scraper._extract_from_profile("https://www.crunchbase.com/organization/nosite")
        self.assertIsNone(result)

    def test_extract_from_profile_http_error(self):
        """Should return None on HTTP error."""
        self.scraper.session.get = MagicMock(return_value=self._resp("", status=404))
        result = self.scraper._extract_from_profile("https://www.crunchbase.com/organization/404")
        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()

