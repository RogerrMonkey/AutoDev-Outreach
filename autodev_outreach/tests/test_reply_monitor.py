import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from autodev_outreach.core.config import Config
from autodev_outreach.pipeline.monitor import ReplyMonitor
from autodev_outreach.core.database import OutreachDB


class TestReplyMonitor(unittest.TestCase):
    def setUp(self):
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        self.db = OutreachDB(self.db_path)
        self.config = Config()
        self.config.imap_email = "test@gmail.com"
        self.config.imap_password = "testpass"
        self.monitor = ReplyMonitor(self.config, self.db)

    def tearDown(self):
        self.db.close()
        os.close(self.db_fd)
        try:
            os.unlink(self.db_path)
        except PermissionError:
            pass

    def _setup_sent_email(self, email_addr="founder@startup.com"):
        from datetime import datetime
        cid = self.db.add_company("Startup", f"https://{email_addr.split('@')[1]}", "desc", "")
        contact_id = self.db.add_contact(cid, email_addr)
        email_id = self.db.add_email(contact_id, "Subject", "Body")
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.db.update_email_status(email_id, "sent", now)
        return email_id

    def test_no_credentials(self):
        self.config.imap_email = ""
        self.config.imap_password = ""
        monitor = ReplyMonitor(self.config, self.db)
        count = monitor.check_replies()
        self.assertEqual(count, 0)

    def test_no_sent_emails(self):
        count = self.monitor.check_replies()
        self.assertEqual(count, 0)

    @patch("autodev_outreach.pipeline.monitor.imaplib.IMAP4_SSL")
    def test_reply_detected(self, mock_imap_class):
        self._setup_sent_email("founder@startup.com")

        mock_mail = MagicMock()
        mock_imap_class.return_value = mock_mail
        mock_mail.login.return_value = ("OK", [])
        mock_mail.select.return_value = ("OK", [b"1"])
        # Simulate finding a reply from the contact
        mock_mail.search.return_value = ("OK", [b"1"])

        # Mock _fetch_email_content to return a positive reply (classifier maps it to 'replied')
        with patch.object(self.monitor, "_fetch_email_content", return_value=("Re: Subject", "Thanks, we'd love to schedule an interview next week.")):
            count = self.monitor.check_replies()
        self.assertEqual(count, 1)

    @patch("autodev_outreach.pipeline.monitor.imaplib.IMAP4_SSL")
    def test_no_reply_found(self, mock_imap_class):
        self._setup_sent_email("founder@startup.com")

        mock_mail = MagicMock()
        mock_imap_class.return_value = mock_mail
        mock_mail.login.return_value = ("OK", [])
        mock_mail.select.return_value = ("OK", [b"1"])
        # No matching emails found
        mock_mail.search.return_value = ("OK", [b""])

        count = self.monitor.check_replies()
        self.assertEqual(count, 0)

    @patch("autodev_outreach.pipeline.monitor.imaplib.IMAP4_SSL")
    def test_multiple_contacts_one_reply(self, mock_imap_class):
        self._setup_sent_email("a@startup1.com")
        self._setup_sent_email("b@startup2.com")

        mock_mail = MagicMock()
        mock_imap_class.return_value = mock_mail
        mock_mail.login.return_value = ("OK", [])
        mock_mail.select.return_value = ("OK", [b"1"])

        # Only first contact replied
        def search_side_effect(charset, criteria):
            if "a@startup1.com" in criteria:
                return ("OK", [b"1"])
            return ("OK", [b""])

        mock_mail.search.side_effect = search_side_effect

        with patch.object(self.monitor, "_fetch_email_content", return_value=("Re: Hi", "We'd love to chat â€” are you available for a phone screen?")):
            count = self.monitor.check_replies()
        self.assertEqual(count, 1)

    def test_reply_classification_positive(self):
        status = self.monitor._classify_reply("We are interested, let's chat next week")
        self.assertEqual(status, "replied")

    def test_reply_classification_autoreply(self):
        status = self.monitor._classify_reply("Automatic reply: I am on vacation")
        self.assertEqual(status, "sent")


if __name__ == "__main__":
    unittest.main()

