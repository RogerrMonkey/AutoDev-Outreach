import os
import tempfile
import unittest
from unittest.mock import patch

from autodev_outreach.core.config import Config
from autodev_outreach.pipeline.email_finder import (
    EmailFinder, _clean_email, _is_valid_contact_email, _is_job_relevant_email,
)
from autodev_outreach.core.utils import extract_domain
from autodev_outreach.core.database import OutreachDB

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
        self.assertIn("founder@devflow.io", emails)
        self.assertIn("jobs@devflow.io", emails)
        # support@ should now be filtered out (not useful for job outreach)
        self.assertNotIn("support@devflow.io", emails)

    def test_extract_emails_filters_junk(self):
        emails = EmailFinder._extract_emails_from_html(SAMPLE_HTML_WITH_JUNK)
        self.assertIn("real@company.com", emails)
        self.assertNotIn("icon@2x.png", emails)
        self.assertNotIn("user@example.com", emails)

    def test_extract_domain(self):
        self.assertEqual(extract_domain("https://www.devflow.io"), "devflow.io")
        self.assertEqual(extract_domain("https://devflow.io"), "devflow.io")
        self.assertEqual(extract_domain("https://sub.devflow.io"), "sub.devflow.io")

    @patch("autodev_outreach.pipeline.email_finder._has_mx_record", return_value=True)
    def test_generate_patterns(self, mock_mx):
        patterns = self.finder._generate_patterns("devflow.io", {})
        emails = [p[0] for p in patterns]
        self.assertIn("contact@devflow.io", emails)
        self.assertIn("hello@devflow.io", emails)
        self.assertIn("careers@devflow.io", emails)
        self.assertIn("jobs@devflow.io", emails)
        # founder@ replaced by job-relevant prefixes
        self.assertNotIn("founder@devflow.io", emails)

    @patch("autodev_outreach.pipeline.email_finder._has_mx_record", return_value=False)
    @patch.object(EmailFinder, "_scrape_for_emails", return_value=[])
    def test_mx_validation(self, _mock_scrape, _mock_mx):
        self.db.add_company("NoMX", "https://nomx.invalid", "desc", "")
        company = self.db.get_company_by_website("https://nomx.invalid")
        added = self.finder.find_emails(company, {})
        self.assertEqual(added, 0)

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

    @patch("autodev_outreach.pipeline.email_finder._has_mx_record", return_value=True)
    @patch.object(EmailFinder, "_scrape_for_emails")
    def test_find_all(self, mock_scrape, _mock_mx):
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

    def test_clean_email_strips_html_entities(self):
        self.assertEqual(_clean_email("u003esupport@company.com"), "support@company.com")
        self.assertEqual(_clean_email("u003chello@test.com"), "hello@test.com")

    def test_clean_email_strips_junk(self):
        self.assertEqual(_clean_email(" <hello@test.com> "), "hello@test.com")
        self.assertIsNone(_clean_email("not-an-email"))

    def test_filter_sentry_dsn_hashes(self):
        self.assertFalse(_is_valid_contact_email("34bc296f61e2b3f3254b6bea3f7122f3@o1.ingest.sentry.io"))
        self.assertFalse(_is_valid_contact_email("77e708048c4747e1a801fa2ef5557ca6@vs-errors.eightfold.ai"))

    def test_filter_support_noreply(self):
        self.assertFalse(_is_valid_contact_email("support@company.com"))
        self.assertFalse(_is_valid_contact_email("noreply@company.com"))
        self.assertFalse(_is_valid_contact_email("no-reply@company.com"))
        self.assertFalse(_is_valid_contact_email("unsubscribe@company.com"))

    def test_valid_contact_emails_pass(self):
        self.assertTrue(_is_valid_contact_email("hello@company.com"))
        self.assertTrue(_is_valid_contact_email("careers@company.com"))
        self.assertTrue(_is_valid_contact_email("founder@company.com"))
        self.assertTrue(_is_valid_contact_email("jobs@company.com"))

    def test_is_job_relevant_email(self):
        self.assertTrue(_is_job_relevant_email("careers@company.com"))
        self.assertTrue(_is_job_relevant_email("jobs@company.com"))
        self.assertTrue(_is_job_relevant_email("hiring@company.com"))
        self.assertFalse(_is_job_relevant_email("hello@company.com"))
        self.assertFalse(_is_job_relevant_email("contact@company.com"))

    def test_extract_emails_filters_sentry_dsns(self):
        html = '<p>Contact: real@company.com</p><script>dsn="52ccb568028e444d91a62848531d87c2@app.getsentry.com"</script>'
        emails = EmailFinder._extract_emails_from_html(html)
        self.assertIn("real@company.com", emails)
        self.assertNotIn("52ccb568028e444d91a62848531d87c2@app.getsentry.com", emails)


if __name__ == "__main__":
    unittest.main()

