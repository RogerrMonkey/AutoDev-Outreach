import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch, call

from autodev_outreach.core.config import Config
from autodev_outreach.pipeline.sender import EmailSender
from autodev_outreach.core.database import OutreachDB


class TestEmailSender(unittest.TestCase):
    def setUp(self):
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        self.db = OutreachDB(self.db_path)
        self.config = Config()
        self.config.smtp_email = "test@gmail.com"
        self.config.smtp_password = "testpass"
        self.config.max_emails_per_day = 20
        self.config.min_delay_seconds = 0
        self.config.max_delay_seconds = 0
        self.sender = EmailSender(self.config, self.db)

    def tearDown(self):
        self.db.close()
        os.close(self.db_fd)
        try:
            os.unlink(self.db_path)
        except PermissionError:
            pass

    def _create_pending_email(self, company_name="TestCo", email="hello@test.com"):
        cid = self.db.add_company(company_name, f"https://{company_name.lower()}.com", "desc", "")
        contact_id = self.db.add_contact(cid, email)
        return self.db.add_email(contact_id, "Test Subject", "Test body content")

    def test_no_pending_emails(self):
        count = self.sender.send_pending()
        self.assertEqual(count, 0)

    def test_dry_run(self):
        self._create_pending_email()
        count = self.sender.send_pending(dry_run=True)
        self.assertEqual(count, 1)
        # Email should still be pending after dry run
        pending = self.db.get_pending_emails()
        self.assertEqual(len(pending), 1)

    @patch("autodev_outreach.pipeline.sender.smtplib.SMTP")
    def test_send_updates_status(self, mock_smtp_class):
        mock_server = MagicMock()
        mock_smtp_class.return_value.__enter__ = MagicMock(return_value=mock_server)
        mock_smtp_class.return_value.__exit__ = MagicMock(return_value=False)

        self._create_pending_email()
        count = self.sender.send_pending()
        self.assertEqual(count, 1)

        # Email should no longer be pending
        pending = self.db.get_pending_emails()
        self.assertEqual(len(pending), 0)

    def test_daily_limit_respected(self):
        self.config.max_emails_per_day = 0
        sender = EmailSender(self.config, self.db)
        self._create_pending_email()
        count = sender.send_pending()
        self.assertEqual(count, 0)

    def test_missing_credentials(self):
        self.config.smtp_email = ""
        self.config.smtp_password = ""
        sender = EmailSender(self.config, self.db)
        self._create_pending_email()
        count = sender.send_pending()
        self.assertEqual(count, 0)

    @patch("autodev_outreach.pipeline.sender.smtplib.SMTP")
    def test_send_multiple_respects_limit(self, mock_smtp_class):
        mock_server = MagicMock()
        mock_smtp_class.return_value.__enter__ = MagicMock(return_value=mock_server)
        mock_smtp_class.return_value.__exit__ = MagicMock(return_value=False)

        self.config.max_emails_per_day = 2
        sender = EmailSender(self.config, self.db)

        for i in range(5):
            self._create_pending_email(f"Co{i}", f"email{i}@test.com")

        count = sender.send_pending()
        self.assertEqual(count, 2)
        # 3 should still be pending
        pending = self.db.get_pending_emails()
        self.assertEqual(len(pending), 3)

    @patch("autodev_outreach.pipeline.sender.time.sleep", return_value=None)
    @patch("autodev_outreach.pipeline.sender.smtplib.SMTP")
    def test_send_retry(self, mock_smtp_class, _mock_sleep):
        mock_server = MagicMock()
        mock_server.sendmail.side_effect = [Exception("x"), Exception("y"), None]
        mock_smtp_class.return_value.__enter__ = MagicMock(return_value=mock_server)
        mock_smtp_class.return_value.__exit__ = MagicMock(return_value=False)

        email_id = self._create_pending_email("RetryCo", "retry@test.com")
        with patch("autodev_outreach.pipeline.sender.smtplib.SMTPException", Exception):
            sent = self.sender.send_pending()
        self.assertEqual(sent, 1)

        with self.db._connect() as conn:
            row = conn.execute("SELECT send_attempts FROM outreach_emails WHERE id = ?", (email_id,)).fetchone()
            self.assertEqual(row["send_attempts"], 3)


if __name__ == "__main__":
    unittest.main()

