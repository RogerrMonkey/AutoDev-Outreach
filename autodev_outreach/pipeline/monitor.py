import email
import imaplib
import logging
from email.header import decode_header
from typing import Any

from autodev_outreach.core.config import Config
from autodev_outreach.core.database import OutreachDB
from autodev_outreach.pipeline.classifier import ReplyClassifier

logger = logging.getLogger(__name__)


class ReplyMonitor:
    """Monitor inbox for replies from contacted companies via IMAP."""

    def __init__(self, config: Config, db: OutreachDB):
        self.config = config
        self.db = db
        self.classifier = ReplyClassifier()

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
                    # Fetch the most recent reply to classify it
                    subject, body = self._fetch_email_content(mail, ids[-1])
                    reply_status = self._classify_reply(body, subject)
                    logger.info("Classified reply from %s as %s", contact_email, reply_status)

                    if reply_status == "sent":
                        continue

                    updated = self.db.mark_reply(contact_email, reply_status, reply_snippet=body[:200])
                    if updated:
                        reply_count += 1
                        logger.info("Reply detected from: %s â†’ %s", contact_email, reply_status)

        finally:
            try:
                mail.logout()
            except imaplib.IMAP4.error:
                pass

        return reply_count

    def _fetch_email_content(self, mail: imaplib.IMAP4_SSL, msg_id: bytes) -> tuple[str, str]:
        """Fetch subject and body text from an email message.

        Returns (subject, body) strings. Falls back to empty strings on errors.
        """
        try:
            status, msg_data = mail.fetch(msg_id, "(RFC822)")
            if status != "OK" or not msg_data or not msg_data[0]:
                return "", ""

            raw = msg_data[0]
            if isinstance(raw, tuple):
                raw_email = raw[1]
            else:
                return "", ""

            msg = email.message_from_bytes(raw_email)

            # Decode subject
            subject = ""
            raw_subject = msg.get("Subject", "")
            if raw_subject:
                decoded_parts = decode_header(raw_subject)
                parts = []
                for part, charset in decoded_parts:
                    if isinstance(part, bytes):
                        parts.append(part.decode(charset or "utf-8", errors="replace"))
                    else:
                        parts.append(part)
                subject = " ".join(parts)

            # Extract body text
            body = ""
            if msg.is_multipart():
                for part in msg.walk():
                    content_type = part.get_content_type()
                    if content_type == "text/plain":
                        payload = part.get_payload(decode=True)
                        if payload:
                            charset = part.get_content_charset() or "utf-8"
                            body = payload.decode(charset, errors="replace")
                            break
            else:
                payload = msg.get_payload(decode=True)
                if payload:
                    charset = msg.get_content_charset() or "utf-8"
                    body = payload.decode(charset, errors="replace")

            return subject, body

        except (imaplib.IMAP4.error, UnicodeDecodeError, ValueError, TypeError):
            logger.exception("Failed to fetch email content for message %s", msg_id)
            return "", ""

    def _classify_reply(self, body: str, subject: str = "") -> str:
        """Classify a reply body into a DB status using ReplyClassifier.

        Mapping (per spec):
            positive  â†’ 'replied'   (interesting reply, mark as replied)
            rejection â†’ 'rejected'
            neutral   â†’ 'sent'      (auto-reply / acknowledgment â€” skip)

        Falls back to 'replied' if the classifier raises unexpectedly.
        """
        try:
            label = self.classifier.classify(body or "", subject or "")
        except Exception:  # pragma: no cover - defensive: keep monitor resilient
            logger.exception("ReplyClassifier raised; defaulting to 'replied'")
            return "replied"

        if label == "positive":
            return "replied"
        if label == "rejection":
            return "rejected"
        # neutral / auto-reply / acknowledgment â€” do not flip status
        return "sent"

