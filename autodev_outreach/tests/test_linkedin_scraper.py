import os
import tempfile
import unittest
from unittest.mock import MagicMock

from autodev_outreach.core.config import Config
from autodev_outreach.scrapers.linkedin import LinkedInScraper, CURATED_LINKEDIN
from autodev_outreach.core.database import OutreachDB


SAMPLE_LINKEDIN_PAGE = """
<html><body>
<a href="https://www.linkedin.com/company/test-co">TestCo</a>
<a href="https://www.linkedin.com/company/dev-inc">Dev Inc</a>
</body></html>
"""

SAMPLE_COMPANY_PAGE = """
<html>
<head><meta name="description" content="TestCo builds amazing developer tools."></head>
<body>
<h1>TestCo</h1>
<a href="https://testco.dev">Visit Website</a>
<a href="https://twitter.com/testco">Twitter</a>
</body></html>
"""


class TestLinkedInScraper(unittest.TestCase):
    def setUp(self):
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        self.db = OutreachDB(self.db_path)
        self.config = Config()
        self.config.scraper_min_delay = 0
        self.config.scraper_max_delay = 0
        self.scraper = LinkedInScraper(self.config, self.db)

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
        """Curated LinkedIn list should have companies."""
        self.assertGreater(len(CURATED_LINKEDIN), 20)

    def test_curated_companies_have_required_fields(self):
        """Each curated company must have name, website, industry, description."""
        for company in CURATED_LINKEDIN:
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
        big_limit = len(CURATED_LINKEDIN) + 10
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

    def test_scrape_public_page_blocked(self):
        """LinkedIn usually blocks scraping â€” should handle gracefully."""
        self.scraper.session.get = MagicMock(return_value=self._resp("", status=999))
        added = self.scraper._scrape_public_page("https://www.linkedin.com/test", 10)
        self.assertEqual(added, 0)

    def test_extract_from_company_page(self):
        """Test extracting company data from a LinkedIn company page."""
        self.scraper.session.get = MagicMock(return_value=self._resp(SAMPLE_COMPANY_PAGE))
        result = self.scraper._extract_from_company_page("https://www.linkedin.com/company/test-co")
        self.assertIsNotNone(result)
        self.assertEqual(result["name"], "TestCo")
        self.assertEqual(result["website"], "https://testco.dev")

    def test_extract_from_company_page_no_website(self):
        """Company page without external link should return None."""
        html = """
        <html><body>
        <h1>InternalOnlyCo</h1>
        <a href="https://www.linkedin.com/company/internal">LI Profile</a>
        </body></html>
        """
        self.scraper.session.get = MagicMock(return_value=self._resp(html))
        result = self.scraper._extract_from_company_page("https://www.linkedin.com/company/internal")
        self.assertIsNone(result)

    def test_extract_from_company_page_http_error(self):
        """Should return None on HTTP error."""
        self.scraper.session.get = MagicMock(return_value=self._resp("", status=404))
        result = self.scraper._extract_from_company_page("https://www.linkedin.com/company/404")
        self.assertIsNone(result)

    def test_scrape_uses_default_max(self):
        """scrape() without explicit max should use config default."""
        self.config.scraper_max_companies = 3
        added = self.scraper.scrape()
        self.assertEqual(added, 3)


if __name__ == "__main__":
    unittest.main()

