import os
import tempfile
import unittest

from autodev_outreach.core.database import OutreachDB


class TestOutreachDB(unittest.TestCase):
    def setUp(self):
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        self.db = OutreachDB(self.db_path)

    def tearDown(self):
        self.db.close()
        os.close(self.db_fd)
        try:
            os.unlink(self.db_path)
        except PermissionError:
            pass

    # â”€â”€ Table creation â”€â”€

    def test_tables_created(self):
        import sqlite3
        conn = sqlite3.connect(self.db_path)
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
        table_names = [t[0] for t in tables]
        conn.close()
        self.assertIn("companies", table_names)
        self.assertIn("contacts", table_names)
        self.assertIn("outreach_emails", table_names)

    # â”€â”€ Companies â”€â”€

    def test_add_company(self):
        cid = self.db.add_company("TestCo", "https://testco.com", "A test company", "SaaS")
        self.assertIsNotNone(cid)

    def test_add_duplicate_company_returns_none(self):
        self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        result = self.db.add_company("TestCo2", "https://testco.com", "desc2", "AI")
        self.assertIsNone(result)

    def test_get_company_by_website(self):
        self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        company = self.db.get_company_by_website("https://testco.com")
        self.assertIsNotNone(company)
        self.assertEqual(company["name"], "TestCo")

    def test_get_company_not_found(self):
        result = self.db.get_company_by_website("https://nonexistent.com")
        self.assertIsNone(result)

    def test_company_exists(self):
        self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        self.assertTrue(self.db.company_exists("https://testco.com"))
        self.assertFalse(self.db.company_exists("https://other.com"))

    def test_get_all_companies(self):
        self.db.add_company("A", "https://a.com", "", "")
        self.db.add_company("B", "https://b.com", "", "")
        companies = self.db.get_all_companies()
        self.assertEqual(len(companies), 2)

    def test_update_company_enrichment(self):
        cid = self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        self.db.update_company_enrichment(cid, mission="Help devs", product_description="Dev tools", keywords="python,ai")
        company = self.db.get_company_by_website("https://testco.com")
        self.assertEqual(company["mission"], "Help devs")
        self.assertEqual(company["product_description"], "Dev tools")
        self.assertEqual(company["keywords"], "python,ai")

    def test_get_companies_without_enrichment(self):
        self.db.add_company("A", "https://a.com", "desc", "SaaS")
        cid = self.db.add_company("B", "https://b.com", "desc", "AI")
        self.db.update_company_enrichment(cid, product_description="Something")
        unenriched = self.db.get_companies_without_enrichment()
        self.assertEqual(len(unenriched), 1)
        self.assertEqual(unenriched[0]["name"], "A")

    # â”€â”€ Contacts â”€â”€

    def test_add_contact(self):
        cid = self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        contact_id = self.db.add_contact(cid, "hello@testco.com", "founder", 0.7, "pattern")
        self.assertIsNotNone(contact_id)

    def test_add_duplicate_contact(self):
        cid = self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        self.db.add_contact(cid, "hello@testco.com")
        result = self.db.add_contact(cid, "hello@testco.com")
        self.assertIsNone(result)

    def test_get_contacts_for_company(self):
        cid = self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        self.db.add_contact(cid, "a@testco.com", confidence_score=0.5)
        self.db.add_contact(cid, "b@testco.com", confidence_score=0.9)
        contacts = self.db.get_contacts_for_company(cid)
        self.assertEqual(len(contacts), 2)
        # Should be ordered by confidence descending
        self.assertEqual(contacts[0]["email"], "b@testco.com")

    def test_get_companies_without_contacts(self):
        cid1 = self.db.add_company("A", "https://a.com", "", "")
        self.db.add_company("B", "https://b.com", "", "")
        self.db.add_contact(cid1, "x@a.com")
        no_contacts = self.db.get_companies_without_contacts()
        self.assertEqual(len(no_contacts), 1)
        self.assertEqual(no_contacts[0]["name"], "B")

    # â”€â”€ Outreach Emails â”€â”€

    def test_add_and_get_pending_email(self):
        cid = self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        contact_id = self.db.add_contact(cid, "hello@testco.com")
        email_id = self.db.add_email(contact_id, "Subject", "Body text")
        self.assertIsNotNone(email_id)
        pending = self.db.get_pending_emails()
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["recipient_email"], "hello@testco.com")
        self.assertEqual(pending[0]["company_name"], "TestCo")

    def test_update_email_status(self):
        cid = self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        contact_id = self.db.add_contact(cid, "hello@testco.com")
        email_id = self.db.add_email(contact_id, "Subject", "Body")
        self.db.update_email_status(email_id, "sent", "2026-03-06 10:00:00")
        pending = self.db.get_pending_emails()
        self.assertEqual(len(pending), 0)

    def test_get_sent_today_count(self):
        from datetime import datetime
        cid = self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        contact_id = self.db.add_contact(cid, "hello@testco.com")
        email_id = self.db.add_email(contact_id, "Subject", "Body")
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.db.update_email_status(email_id, "sent", now)
        self.assertEqual(self.db.get_sent_today_count(), 1)

    def test_get_contacts_without_emails(self):
        cid = self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        c1 = self.db.add_contact(cid, "a@testco.com")
        self.db.add_contact(cid, "b@testco.com")
        self.db.add_email(c1, "Sub", "Body")
        no_emails = self.db.get_contacts_without_emails()
        self.assertEqual(len(no_emails), 1)
        self.assertEqual(no_emails[0]["email"], "b@testco.com")

    # â”€â”€ Reply tracking â”€â”€

    def test_mark_reply(self):
        from datetime import datetime
        cid = self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        contact_id = self.db.add_contact(cid, "hello@testco.com")
        email_id = self.db.add_email(contact_id, "Subject", "Body")
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.db.update_email_status(email_id, "sent", now)
        result = self.db.mark_reply("hello@testco.com")
        self.assertTrue(result)
        # Shouldn't match a non-contacted email
        result2 = self.db.mark_reply("random@other.com")
        self.assertFalse(result2)

    def test_get_all_contacted_emails(self):
        from datetime import datetime
        cid = self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        c1 = self.db.add_contact(cid, "a@testco.com")
        c2 = self.db.add_contact(cid, "b@testco.com")
        e1 = self.db.add_email(c1, "Sub", "Body")
        self.db.add_email(c2, "Sub", "Body")  # still pending
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.db.update_email_status(e1, "sent", now)
        contacted = self.db.get_all_contacted_emails()
        self.assertEqual(len(contacted), 1)
        self.assertIn("a@testco.com", contacted)

    # â”€â”€ Stats â”€â”€

    def test_get_stats(self):
        cid = self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        contact_id = self.db.add_contact(cid, "hello@testco.com")
        self.db.add_email(contact_id, "Sub", "Body")
        stats = self.db.get_stats()
        self.assertEqual(stats["companies"], 1)
        self.assertEqual(stats["contacts"], 1)
        self.assertEqual(stats["pending"], 1)
        self.assertEqual(stats["total_emails"], 1)
        self.assertIn("followups", stats)
        self.assertIn("hiring_companies", stats)

    # â”€â”€ New column tests â”€â”€

    def test_add_company_with_new_fields(self):
        cid = self.db.add_company(
            "TestCo", "https://testco.com", "desc", "SaaS",
            location="San Francisco", is_hiring=True, yc_slug="testco",
        )
        self.assertIsNotNone(cid)
        company = self.db.get_company_by_website("https://testco.com")
        self.assertEqual(company["location"], "San Francisco")
        self.assertEqual(company["is_hiring"], 1)
        self.assertEqual(company["yc_slug"], "testco")

    def test_update_company_enrichment_with_founder(self):
        cid = self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        self.db.update_company_enrichment(cid, founder_name="Jane Doe", is_hiring=True)
        company = self.db.get_company_by_website("https://testco.com")
        self.assertEqual(company["founder_name"], "Jane Doe")
        self.assertEqual(company["is_hiring"], 1)

    def test_update_contact_match_score(self):
        cid = self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        contact_id = self.db.add_contact(cid, "hello@testco.com")
        self.db.update_contact_match_score(contact_id, 0.75)
        contacts = self.db.get_contacts_for_company(cid)
        self.assertEqual(contacts[0]["match_score"], 0.75)

    def test_followup_email(self):
        cid = self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        contact_id = self.db.add_contact(cid, "hello@testco.com")
        email_id = self.db.add_followup_email(contact_id, "Re: Subject", "Follow up body", 1)
        self.assertIsNotNone(email_id)
        pending = self.db.get_pending_emails()
        self.assertEqual(len(pending), 1)

    # â”€â”€ Tracking â”€â”€

    def test_set_and_get_tracking_id(self):
        cid = self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        contact_id = self.db.add_contact(cid, "hello@testco.com")
        email_id = self.db.add_email(contact_id, "Subject", "Body")
        self.db.set_email_tracking_id(email_id, "abc123")
        email = self.db.get_email_by_tracking_id("abc123")
        self.assertIsNotNone(email)
        self.assertEqual(email["id"], email_id)

    def test_get_email_by_tracking_id_not_found(self):
        result = self.db.get_email_by_tracking_id("nonexistent")
        self.assertIsNone(result)

    def test_record_email_open(self):
        cid = self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        contact_id = self.db.add_contact(cid, "hello@testco.com")
        email_id = self.db.add_email(contact_id, "Subject", "Body")
        self.db.set_email_tracking_id(email_id, "track001")
        result = self.db.record_email_open("track001")
        self.assertTrue(result)
        email = self.db.get_email_by_tracking_id("track001")
        self.assertEqual(email["open_count"], 1)
        self.assertIsNotNone(email["opened_at"])

    def test_record_email_open_increments(self):
        cid = self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        contact_id = self.db.add_contact(cid, "hello@testco.com")
        email_id = self.db.add_email(contact_id, "Subject", "Body")
        self.db.set_email_tracking_id(email_id, "track002")
        self.db.record_email_open("track002")
        self.db.record_email_open("track002")
        email = self.db.get_email_by_tracking_id("track002")
        self.assertEqual(email["open_count"], 2)

    def test_record_email_open_invalid_tracking_id(self):
        result = self.db.record_email_open("nonexistent")
        self.assertFalse(result)

    def test_record_link_click(self):
        cid = self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        contact_id = self.db.add_contact(cid, "hello@testco.com")
        email_id = self.db.add_email(contact_id, "Subject", "Body")
        self.db.set_email_tracking_id(email_id, "track003")
        result = self.db.record_link_click("track003", "github", "https://github.com/user")
        self.assertTrue(result)
        email = self.db.get_email_by_tracking_id("track003")
        self.assertEqual(email["click_count"], 1)

    def test_record_link_click_invalid_tracking_id(self):
        result = self.db.record_link_click("nonexistent", "github", "https://github.com")
        self.assertFalse(result)

    def test_get_tracking_stats(self):
        stats = self.db.get_tracking_stats()
        self.assertIn("total_sent", stats)
        self.assertIn("total_opened", stats)
        self.assertIn("open_rate", stats)
        self.assertIn("total_clicks", stats)
        self.assertIn("click_rate", stats)
        self.assertEqual(stats["total_sent"], 0)

    # â”€â”€ Successful patterns â”€â”€

    def test_save_and_get_successful_pattern(self):
        cid = self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        contact_id = self.db.add_contact(cid, "hello@testco.com")
        email_id = self.db.add_email(contact_id, "Subject", "Great email body")
        result = self.db.save_successful_pattern(
            email_id, "TestCo", "SaaS", "Great email body", "Subject", 3
        )
        self.assertIsNotNone(result)
        patterns = self.db.get_successful_patterns()
        self.assertEqual(len(patterns), 1)
        self.assertEqual(patterns[0]["company_name"], "TestCo")

    def test_get_successful_patterns_by_industry(self):
        cid = self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        contact_id = self.db.add_contact(cid, "hello@testco.com")
        email_id = self.db.add_email(contact_id, "Subject", "Body")
        self.db.save_successful_pattern(email_id, "TestCo", "SaaS", "snippet", "Subject", 5)

        cid2 = self.db.add_company("AICo", "https://aico.com", "ai company", "AI/ML")
        contact_id2 = self.db.add_contact(cid2, "hello@aico.com")
        email_id2 = self.db.add_email(contact_id2, "Subject2", "Body2")
        self.db.save_successful_pattern(email_id2, "AICo", "AI/ML", "ai snippet", "Subject2", 4)

        saas_patterns = self.db.get_successful_patterns(industry="SaaS")
        self.assertEqual(len(saas_patterns), 1)
        self.assertEqual(saas_patterns[0]["industry"], "SaaS")

    def test_extract_and_save_successful_emails(self):
        cid = self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        contact_id = self.db.add_contact(cid, "hello@testco.com")
        email_id = self.db.add_email(contact_id, "Subject", "Hello world\n\nBest,\nMe")
        self.db.update_email_status(email_id, "replied")
        saved = self.db.extract_and_save_successful_emails()
        self.assertEqual(saved, 1)
        # Second call should not duplicate
        saved2 = self.db.extract_and_save_successful_emails()
        self.assertEqual(saved2, 0)

    # â”€â”€ RAG / Company embeddings â”€â”€

    def test_save_and_get_company_embedding(self):
        cid = self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        self.db.save_company_embedding(cid, "Full enrichment text for TestCo", "react, node")
        text = self.db.get_company_enrichment_text(cid)
        self.assertEqual(text, "Full enrichment text for TestCo")

    def test_get_company_enrichment_text_not_found(self):
        text = self.db.get_company_enrichment_text(9999)
        self.assertIsNone(text)

    def test_save_company_embedding_upserts(self):
        cid = self.db.add_company("TestCo", "https://testco.com", "desc", "SaaS")
        self.db.save_company_embedding(cid, "Version 1")
        self.db.save_company_embedding(cid, "Version 2")
        text = self.db.get_company_enrichment_text(cid)
        self.assertEqual(text, "Version 2")


if __name__ == "__main__":
    unittest.main()

