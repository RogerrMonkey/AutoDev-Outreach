import os
import tempfile
import unittest
from unittest.mock import patch, MagicMock

from autodev_outreach.core.config import Config
from autodev_outreach.core.database import OutreachDB
from autodev_outreach.scrapers.yc import YCScraper
from autodev_outreach.pipeline.enricher import WebsiteEnricher
from autodev_outreach.pipeline.email_finder import EmailFinder
from autodev_outreach.pipeline.generator import EmailGenerator
from autodev_outreach.pipeline.sender import EmailSender

SAMPLE_COMPANY_HITS = [
    {
        "name": "IntegrationCo",
        "website": "https://integrationco.com",
        "one_liner": "Integration testing platform for modern teams",
        "industries": ["Developer Tools"],
    },
]

SAMPLE_HTML = """
<html>
<head><meta property="og:description" content="Integration testing platform"></head>
<body>
<h1>IntegrationCo</h1>
<p>We help teams build better software with automated integration testing built on Python and React.</p>
<p>Contact us at hello@integrationco.com</p>
</body>
</html>
"""

MOCK_LLM_RESPONSE = (
    "Hi,\n\nIntegrationCo is tackling a real pain point with automated integration testing for modern teams. "
    "I built EduMeet, a full-stack booking system with real-time features using React and Node.js â€” "
    "similar engineering to what you're doing. Resume attached, happy to chat if there's a fit on your team."
)


class TestIntegration(unittest.TestCase):
    """End-to-end test with all external calls mocked."""

    def setUp(self):
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        self.db = OutreachDB(self.db_path)
        self.config = Config()
        self.config.scraper_min_delay = 0
        self.config.scraper_max_delay = 0
        self.config.smtp_email = "test@gmail.com"
        self.config.smtp_password = "testpass"
        self.config.sender_name = "Test User"
        self.config.min_delay_seconds = 0
        self.config.max_delay_seconds = 0

    def tearDown(self):
        self.db.close()
        os.close(self.db_fd)
        try:
            os.unlink(self.db_path)
        except PermissionError:
            pass

    @patch("autodev_outreach.pipeline.sender.smtplib.SMTP")
    @patch("autodev_outreach.pipeline.generator.EmailGenerator._call_llm")
    @patch.object(EmailFinder, "_scrape_for_emails")
    @patch.object(WebsiteEnricher, "_fetch_page")
    @patch.object(YCScraper, "_fetch_page")
    def test_full_pipeline(
        self, mock_yc_fetch, mock_web_fetch, mock_email_scrape,
        mock_llm, mock_smtp_class
    ):
        # Setup mocks
        mock_yc_fetch.side_effect = [SAMPLE_COMPANY_HITS, []]
        mock_web_fetch.return_value = SAMPLE_HTML
        mock_email_scrape.return_value = ["hello@integrationco.com"]
        mock_llm.return_value = MOCK_LLM_RESPONSE

        mock_server = MagicMock()
        mock_smtp_class.return_value.__enter__ = MagicMock(return_value=mock_server)
        mock_smtp_class.return_value.__exit__ = MagicMock(return_value=False)

        # Step 1: Scrape
        scraper = YCScraper(self.config, self.db)
        added = scraper.scrape(max_companies=5)
        self.assertEqual(added, 1)

        # Step 2: Enrich
        enricher = WebsiteEnricher(self.config, self.db)
        enriched = enricher.enrich_all()
        self.assertEqual(enriched, 1)

        # Step 3: Find emails
        finder = EmailFinder(self.config, self.db)
        contacts = finder.find_all()
        self.assertGreater(contacts, 0)

        # Step 4: Generate emails
        generator = EmailGenerator(self.config, self.db)
        generated = generator.generate_all()
        self.assertGreater(generated, 0)

        # Step 5: Send (dry run first)
        sender = EmailSender(self.config, self.db)
        previewed = sender.send_pending(dry_run=True)
        self.assertGreater(previewed, 0)

        # Emails should still be pending after dry run
        pending_before = self.db.get_pending_emails()
        self.assertGreater(len(pending_before), 0)

        # Actually send
        sent = sender.send_pending()
        self.assertGreater(sent, 0)

        # Verify stats
        stats = self.db.get_stats()
        self.assertEqual(stats["companies"], 1)
        self.assertGreater(stats["contacts"], 0)
        self.assertGreater(stats["sent"], 0)
        self.assertEqual(stats["pending"], 0)


if __name__ == "__main__":
    unittest.main()

