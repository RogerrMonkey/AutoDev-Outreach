"""Tests for job board email scraping module."""

import unittest
from unittest.mock import MagicMock, patch

from autodev_outreach.pipeline.job_boards import JobBoardScraper


class TestJobBoardScraper(unittest.TestCase):

    def setUp(self):
        self.scraper = JobBoardScraper(user_agent="TestAgent/1.0", timeout=5)

    @patch("autodev_outreach.pipeline.job_boards.requests.Session")
    def test_find_job_emails_from_careers_page(self, mock_session_cls):
        """Test extracting emails from a /careers page."""
        mock_session = MagicMock()
        self.scraper.session = mock_session

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = '<html><body>Apply to hiring@acme.io</body></html>'
        mock_session.get.return_value = mock_resp

        emails = self.scraper.find_job_emails("https://acme.io", "Acme")
        self.assertIn("hiring@acme.io", emails)

    @patch("autodev_outreach.pipeline.job_boards.requests.Session")
    def test_find_job_emails_filters_non_job_emails(self, mock_session_cls):
        """Non job-relevant emails are excluded."""
        mock_session = MagicMock()
        self.scraper.session = mock_session

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = '<html><body>Contact support@acme.io or billing@acme.io</body></html>'
        mock_session.get.return_value = mock_resp

        emails = self.scraper.find_job_emails("https://acme.io", "Acme")
        self.assertNotIn("support@acme.io", emails)
        self.assertNotIn("billing@acme.io", emails)

    @patch("autodev_outreach.pipeline.job_boards.requests.Session")
    def test_find_job_emails_handles_errors(self, mock_session_cls):
        """Network errors don't crash the scraper."""
        import requests as req_lib

        mock_session = MagicMock()
        self.scraper.session = mock_session
        mock_session.get.side_effect = req_lib.RequestException("timeout")

        emails = self.scraper.find_job_emails("https://acme.io", "Acme")
        self.assertEqual(emails, [])

    def test_company_slug_generation(self):
        """Test the slug conversion from company name."""
        slug = self.scraper._company_to_slug("Acme Corp")
        self.assertEqual(slug, "acme-corp")

        slug = self.scraper._company_to_slug("My AI Startup")
        self.assertEqual(slug, "my-ai-startup")

    @patch("autodev_outreach.pipeline.job_boards.requests.Session")
    def test_deduplicates_emails(self, mock_session_cls):
        """Same email found on multiple pages should appear once."""
        mock_session = MagicMock()
        self.scraper.session = mock_session

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = '<html><body>hiring@acme.io hiring@acme.io</body></html>'
        mock_session.get.return_value = mock_resp

        emails = self.scraper.find_job_emails("https://acme.io", "Acme")
        self.assertEqual(len([e for e in emails if e == "hiring@acme.io"]), 1)


if __name__ == "__main__":
    unittest.main()

