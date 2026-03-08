import email
import imaplib
import logging
from email.header import decode_header
from typing import Any, Optional

from auto_outreach.config import Config
from auto_outreach.tracker.database import OutreachDB

logger = logging.getLogger(__name__)


class ReplyMonitor:
    """Monitor inbox for replies from contacted companies via IMAP."""

    def __init__(self, config: Config, db: OutreachDB):
        self.config = config
        self.db = db

    def check_replies(self) -> int:
        """Check inbox for replies. Returns count of new replies detected."""
        if not self.config.imap_email or not self.config.imap_password:
            logger.error("IMAP credentials not configured. Set IMAP_EMAIL and IMAP_PASSWORD in .env")
            return 0

        contacted_emails = self.db.get_all_contacted_emails()
        if not contacted_emails:
            logger.info("No sent emails to check replies for")
            return 0

        logger.info("Checking replies from %d contacted addresses", len(contacted_emails))

        try:
            replies = self._scan_inbox(contacted_emails)
            logger.info("Found %d new replies", replies)
            return replies
        except imaplib.IMAP4.error:
            logger.exception("IMAP connection error")
            return 0

    def _scan_inbox(self, contacted_emails: list[str]) -> int:
        """Connect to IMAP and scan for replies. Returns count of matches."""
        reply_count = 0

        mail = imaplib.IMAP4_SSL(self.config.imap_server, self.config.imap_port)
        try:
            mail.login(self.config.imap_email, self.config.imap_password)
            mail.select("INBOX")

            # Search for emails from any of the contacted addresses
            for contact_email in contacted_emails:
                search_criteria = f'(FROM "{contact_email}")'
                status, message_ids = mail.search(None, search_criteria)

                if status != "OK" or not message_ids[0]:
                    continue

                ids = message_ids[0].split()
                if ids:
                    updated = self.db.mark_reply(contact_email)
                    if updated:
                        reply_count += 1
                        logger.info("Reply detected from: %s", contact_email)

        finally:
            try:
                mail.logout()
            except Exception:
                pass

        return reply_count
