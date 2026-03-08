import logging
import random
import re
import smtplib
import time
import uuid
from datetime import datetime
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import Any

from auto_outreach.config import Config
from auto_outreach.tracker.database import OutreachDB

logger = logging.getLogger(__name__)


class EmailSender:
    """Send pending outreach emails via SMTP with anti-spam protections."""

    def __init__(self, config: Config, db: OutreachDB):
        self.config = config
        self.db = db

    def _get_daily_limit(self) -> int:
        """Return today's sending limit, accounting for warmup if enabled."""
        if not self.config.warmup_enabled:
            return self.config.max_emails_per_day

        # Determine account age by looking at first sent email
        with self.db._connect() as conn:
            row = conn.execute(
                "SELECT MIN(sent_at) as first_sent FROM outreach_emails WHERE status IN ('sent','replied','interview','rejected')"
            ).fetchone()

        if not row or not row["first_sent"]:
            # No emails sent yet — use week1 limit
            return self.config.warmup_week1

        first_sent = datetime.strptime(row["first_sent"], "%Y-%m-%d %H:%M:%S")
        days_active = (datetime.now() - first_sent).days

        if days_active < 7:
            return self.config.warmup_week1
        elif days_active < 14:
            return self.config.warmup_week2
        elif days_active < 21:
            return self.config.warmup_week3
        else:
            return self.config.max_emails_per_day

    def send_pending(self, dry_run: bool = False) -> int:
        """Send all pending emails within daily limits. Returns count sent."""
        daily_limit = self._get_daily_limit()
        sent_today = self.db.get_sent_today_count()
        remaining = daily_limit - sent_today

        if remaining <= 0:
            logger.info("Daily limit reached (%d sent today, limit %d). Stopping.", sent_today, daily_limit)
            return 0

        pending = self.db.get_pending_emails()
        if not pending:
            logger.info("No pending emails to send")
            return 0

        to_send = pending[:remaining]
        logger.info(
            "Sending %d emails (%d pending, %d remaining today, limit=%d)",
            len(to_send), len(pending), remaining, daily_limit,
        )

        if dry_run:
            return self._dry_run(to_send)

        if not self.config.smtp_email or not self.config.smtp_password:
            logger.error("SMTP credentials not configured. Set SMTP_EMAIL and SMTP_PASSWORD in .env")
            return 0

        return self._send_batch(to_send)

    def _dry_run(self, emails: list[dict[str, Any]]) -> int:
        """Preview emails without sending."""
        resume_path = self._get_resume_path()
        for email_data in emails:
            logger.info(
                "[DRY RUN] To: %s | Subject: %s | Company: %s",
                email_data["recipient_email"],
                email_data["subject"],
                email_data["company_name"],
            )
            print(f"\n{'='*60}")
            print(f"To: {email_data['recipient_email']}")
            print(f"Subject: {email_data['subject']}")
            print(f"Company: {email_data['company_name']}")
            if resume_path:
                print(f"Attachment: {resume_path.name}")
            print(f"{'='*60}")
            print(email_data["body"])
            print(f"{'='*60}\n")

        logger.info("[DRY RUN] Would send %d emails", len(emails))
        return len(emails)

    def _send_batch(self, emails: list[dict[str, Any]]) -> int:
        """Actually send emails via SMTP."""
        sent_count = 0

        try:
            with smtplib.SMTP(self.config.smtp_server, self.config.smtp_port) as server:
                if self.config.smtp_use_tls:
                    server.starttls()
                server.login(self.config.smtp_email, self.config.smtp_password)

                for i, email_data in enumerate(emails):
                    success = self._send_one(server, email_data)
                    if success:
                        sent_count += 1

                    # Random delay between sends (skip after last)
                    if i < len(emails) - 1:
                        delay = random.randint(
                            self.config.min_delay_seconds,
                            self.config.max_delay_seconds,
                        )
                        logger.info("Waiting %d seconds before next email...", delay)
                        time.sleep(delay)

        except smtplib.SMTPAuthenticationError:
            logger.error("SMTP authentication failed. Check your email and app password.")
        except smtplib.SMTPException:
            logger.exception("SMTP connection error")

        logger.info("Sent %d/%d emails", sent_count, len(emails))
        return sent_count

    def _get_resume_path(self) -> Path | None:
        """Get the resume file path if configured and exists."""
        resume_str = self.config.resume_path
        if not resume_str:
            return None
        p = Path(resume_str)
        if not p.is_absolute():
            p = Path(__file__).parent.parent.parent / p
        if p.exists() and p.suffix.lower() == ".pdf":
            return p
        return None

    def _send_one(self, server: smtplib.SMTP, email_data: dict[str, Any]) -> bool:
        """Send a single email with optional tracking and resume attachment."""
        recipient = email_data["recipient_email"]
        subject = email_data["subject"]
        body = email_data["body"]
        email_id = email_data["id"]

        resume_path = self._get_resume_path()

        # Generate tracking ID
        tracking_id = uuid.uuid4().hex[:16]
        self.db.set_email_tracking_id(email_id, tracking_id)

        # Build HTML body with tracking pixel and wrapped links
        html_body = self._build_tracked_html(body, tracking_id)

        msg = MIMEMultipart("mixed")

        # Add both plain text and HTML versions
        text_part = MIMEMultipart("alternative")
        text_part.attach(MIMEText(body, "plain", "utf-8"))
        text_part.attach(MIMEText(html_body, "html", "utf-8"))
        msg.attach(text_part)

        if resume_path:
            with open(resume_path, "rb") as f:
                pdf = MIMEApplication(f.read(), _subtype="pdf")
                pdf.add_header("Content-Disposition", "attachment", filename=resume_path.name)
                msg.attach(pdf)

        msg["From"] = self.config.smtp_email
        msg["To"] = recipient
        msg["Subject"] = subject
        msg["Reply-To"] = self.config.smtp_email

        try:
            server.sendmail(self.config.smtp_email, [recipient], msg.as_string())
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self.db.update_email_status(email_id, "sent", now)
            logger.info("Sent email to %s (%s)", recipient, email_data["company_name"])
            return True
        except smtplib.SMTPException:
            logger.exception("Failed to send email to %s", recipient)
            return False

    def _build_tracked_html(self, body: str, tracking_id: str) -> str:
        """Convert plain text body to HTML with tracking pixel and wrapped links."""
        tracking_base = self.config.tracking_base_url

        # Escape HTML entities in body
        import html
        escaped = html.escape(body)

        # Wrap URLs in signature with click tracking
        if tracking_base:
            def wrap_link(match: re.Match) -> str:
                url = match.group(0)
                # Determine link name from context
                link_name = "link"
                before = escaped[:match.start()].lower()
                for name in ["github", "portfolio", "resume", "linkedin"]:
                    if name in before[-20:]:
                        link_name = name
                        break
                tracked_url = f"{tracking_base}/click/{tracking_id}/{link_name}?url={url}"
                return f'<a href="{tracked_url}">{url}</a>'

            escaped = re.sub(r'https?://[^\s<>"]+', wrap_link, escaped)

        # Convert newlines to <br> for HTML
        html_body = escaped.replace("\n", "<br>\n")

        # Add tracking pixel
        pixel = ""
        if tracking_base:
            pixel = f'<img src="{tracking_base}/open/{tracking_id}" width="1" height="1" style="display:none" alt="" />'

        return f"""<html><body style="font-family: Arial, sans-serif; font-size: 14px; color: #333;">
<p>{html_body}</p>
{pixel}
</body></html>"""
