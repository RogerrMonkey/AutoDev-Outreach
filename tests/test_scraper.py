import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from auto_outreach.config import Config
from auto_outreach.scraper.yc_scraper import YCScraper
from auto_outreach.tracker.database import OutreachDB


def _make_algolia_response(hits: list) -> dict:
    """Build a mock Algolia API response."""
    return {"results": [{"hits": hits}]}


SAMPLE_HITS = [
    {
        "name": "TestStartup",
        "website": "https://teststartup.com",
        "one_liner": "AI-powered testing platform",
        "industries": ["B2B", "SaaS"],
    },
    {
        "name": "DevFlow",
        "website": "devflow.io",
        "one_liner": "Developer workflow automation",
        "tags": ["Developer Tools", "Automation"],
    },
    {
        "name": "NoWebsite",
        "website": "",
        "one_liner": "Missing website",
        "industries": [],
    },
]


class TestYCScraper(unittest.TestCase):
    def setUp(self):
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        self.db = OutreachDB(self.db_path)
        self.config = Config()
        self.config.scraper_min_delay = 0
        self.config.scraper_max_delay = 0
        self.scraper = YCScraper(self.config, self.db)

    def tearDown(self):
        self.db.close()
        os.close(self.db_fd)
        try:
            os.unlink(self.db_path)
        except PermissionError:
            pass

    @patch("auto_outreach.scraper.yc_scraper.YCScraper._fetch_page")
    def test_scrape_adds_companies(self, mock_fetch):
        mock_fetch.side_effect = [SAMPLE_HITS, []]
        added = self.scraper.scrape(max_companies=10)
        # 3 hits, but one has no website → 2 added
        self.assertEqual(added, 2)
        companies = self.db.get_all_companies()
        self.assertEqual(len(companies), 2)

    @patch("auto_outreach.scraper.yc_scraper.YCScraper._fetch_page")
    def test_scrape_skips_duplicates(self, mock_fetch):
        mock_fetch.side_effect = [SAMPLE_HITS, SAMPLE_HITS, []]
        added = self.scraper.scrape(max_companies=10)
        # Second batch is all duplicates
        self.assertEqual(added, 2)

    @patch("auto_outreach.scraper.yc_scraper.YCScraper._fetch_page")
    def test_scrape_respects_max(self, mock_fetch):
        mock_fetch.side_effect = [SAMPLE_HITS, []]
        added = self.scraper.scrape(max_companies=1)
        self.assertEqual(added, 1)

    @patch("auto_outreach.scraper.yc_scraper.YCScraper._fetch_page")
    def test_scrape_handles_fetch_error(self, mock_fetch):
        import requests
        mock_fetch.side_effect = requests.RequestException("Connection error")
        added = self.scraper.scrape(max_companies=10)
        self.assertEqual(added, 0)

    def test_normalize_url(self):
        self.assertEqual(YCScraper._normalize_url("https://example.com/"), "https://example.com")
        self.assertEqual(YCScraper._normalize_url("example.com"), "https://example.com")
        self.assertEqual(YCScraper._normalize_url("http://Example.COM"), "http://example.com")
        self.assertEqual(YCScraper._normalize_url(""), "")

    def test_extract_industry(self):
        self.assertEqual(YCScraper._extract_industry({"industries": ["AI", "SaaS"]}), "AI, SaaS")
        self.assertEqual(YCScraper._extract_industry({"tags": ["Dev Tools"]}), "Dev Tools")
        self.assertEqual(YCScraper._extract_industry({}), "")


if __name__ == "__main__":
    unittest.main()
