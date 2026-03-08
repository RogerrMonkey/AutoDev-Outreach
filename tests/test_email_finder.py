import os
import tempfile
import unittest
from unittest.mock import patch

from auto_outreach.config import Config
from auto_outreach.email_finder.finder import EmailFinder
from auto_outreach.tracker.database import OutreachDB

SAMPLE_CONTACT_HTML = """
<html>
<body>
<h1>Contact Us</h1>
<p>Reach us at hello@devflow.io or support@devflow.io</p>
<p>For careers: jobs@devflow.io</p>
<a href="mailto:founder@devflow.io">Email the founder</a>
</body>
</html>
"""

SAMPLE_HTML_WITH_JUNK = """
<html>
<body>
<p>Contact: real@company.com</p>
<p>Icons: icon@2x.png</p>
<p>Example: user@example.com</p>
</body>
</html>
"""


class TestEmailFinder(unittest.TestCase):
    def setUp(self):
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        self.db = OutreachDB(self.db_path)
        self.config = Config()
        self.config.enrichment_timeout = 5
        self.finder = EmailFinder(self.config, self.db)

    def tearDown(self):
        self.db.close()
        os.close(self.db_fd)
        try:
            os.unlink(self.db_path)
        except PermissionError:
            pass

    def test_extract_emails_from_html(self):
        emails = EmailFinder._extract_emails_from_html(SAMPLE_CONTACT_HTML)
        self.assertIn("hello@devflow.io", emails)
        self.assertIn("support@devflow.io", emails)
        self.assertIn("founder@devflow.io", emails)

    def test_extract_emails_filters_junk(self):
        emails = EmailFinder._extract_emails_from_html(SAMPLE_HTML_WITH_JUNK)
        self.assertIn("real@company.com", emails)
        self.assertNotIn("icon@2x.png", emails)
        self.assertNotIn("user@example.com", emails)

    def test_extract_domain(self):
        self.assertEqual(EmailFinder._extract_domain("https://www.devflow.io"), "devflow.io")
        self.assertEqual(EmailFinder._extract_domain("https://devflow.io"), "devflow.io")
        self.assertEqual(EmailFinder._extract_domain("https://sub.devflow.io"), "sub.devflow.io")

    def test_generate_patterns(self):
        patterns = self.finder._generate_patterns("devflow.io")
        emails = [p[0] for p in patterns]
        self.assertIn("contact@devflow.io", emails)
        self.assertIn("hello@devflow.io", emails)
        self.assertIn("founder@devflow.io", emails)

    @patch.object(EmailFinder, "_scrape_for_emails")
    def test_find_emails_with_scraped(self, mock_scrape):
        mock_scrape.return_value = ["hello@devflow.io"]
        cid = self.db.add_company("DevFlow", "https://devflow.io", "desc", "")
        company = self.db.get_company_by_website("https://devflow.io")
        added = self.finder.find_emails(company)
        self.assertGreater(added, 0)
        contacts = self.db.get_contacts_for_company(cid)
        scraped = [c for c in contacts if c["source"] == "scraped"]
        self.assertTrue(len(scraped) > 0)
        self.assertEqual(scraped[0]["confidence_score"], 0.9)

    @patch.object(EmailFinder, "_scrape_for_emails")
    def test_find_emails_fallback(self, mock_scrape):
        mock_scrape.return_value = []
        cid = self.db.add_company("Empty", "https://empty.com", "desc", "")
        company = self.db.get_company_by_website("https://empty.com")
        added = self.finder.find_emails(company)
        self.assertGreater(added, 0)  # Should have pattern + fallback emails

    @patch.object(EmailFinder, "_scrape_for_emails")
    def test_find_all(self, mock_scrape):
        mock_scrape.return_value = []
        self.db.add_company("A", "https://a.com", "", "")
        self.db.add_company("B", "https://b.com", "", "")
        total = self.finder.find_all()
        self.assertGreater(total, 0)

    def test_no_duplicate_contacts(self):
        cid = self.db.add_company("DevFlow", "https://devflow.io", "desc", "")
        self.db.add_contact(cid, "hello@devflow.io", confidence_score=0.9, source="scraped")
        # Trying to add same email again should return None
        result = self.db.add_contact(cid, "hello@devflow.io")
        self.assertIsNone(result)

    def test_compute_match_score(self):
        # Config has 15 skills; "react" and "python" match
        score = self.finder._compute_match_score("react, python, kubernetes")
        self.assertGreater(score, 0.0)
        self.assertLessEqual(score, 1.0)

    def test_compute_match_score_empty(self):
        self.assertEqual(self.finder._compute_match_score(""), 0.0)

    @patch.object(EmailFinder, "_scrape_for_emails")
    def test_find_emails_sets_match_score(self, mock_scrape):
        mock_scrape.return_value = ["hello@devflow.io"]
        cid = self.db.add_company("DevFlow", "https://devflow.io", "desc", "")
        self.db.update_company_enrichment(cid, keywords="react, python")
        company = self.db.get_company_by_website("https://devflow.io")
        self.finder.find_emails(company)
        contacts = self.db.get_contacts_for_company(cid)
        self.assertGreater(contacts[0]["match_score"], 0)


if __name__ == "__main__":
    unittest.main()
