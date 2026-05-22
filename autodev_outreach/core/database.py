import logging
import re
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

SCHEMA_PATH = Path(__file__).parent / "schema.sql"

# Columns added after initial schema â€” migration adds these to existing DBs
_MIGRATIONS = [
    ("companies", "founder_name", "TEXT DEFAULT ''"),
    ("companies", "is_hiring", "INTEGER DEFAULT 0"),
    ("companies", "location", "TEXT DEFAULT ''"),
    ("companies", "yc_slug", "TEXT DEFAULT ''"),
    ("contacts", "match_score", "REAL DEFAULT 0.0"),
    ("outreach_emails", "is_followup", "INTEGER DEFAULT 0"),
    ("outreach_emails", "followup_number", "INTEGER DEFAULT 0"),
    ("outreach_emails", "opened_at", "DATETIME"),
    ("outreach_emails", "open_count", "INTEGER DEFAULT 0"),
    ("outreach_emails", "click_count", "INTEGER DEFAULT 0"),
    ("outreach_emails", "tracking_id", "TEXT"),
    ("outreach_emails", "send_attempts", "INTEGER DEFAULT 0"),
    ("outreach_emails", "reply_snippet", "TEXT DEFAULT ''"),
]


class OutreachDB:
    """SQLite database layer for outreach tracking."""

    def __init__(self, db_path: str = "outreach.db"):
        self.db_path = db_path
        self.init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def close(self) -> None:
        """No-op â€” connections are opened/closed per operation via context managers."""
        pass

    def init_db(self) -> None:
        """Create tables from schema.sql if they don't exist, then run migrations."""
        schema = SCHEMA_PATH.read_text(encoding="utf-8")
        with self._connect() as conn:
            conn.executescript(schema)
            # Migrate: add columns that may be missing in older databases
            for table, column, col_type in _MIGRATIONS:
                try:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")
                except sqlite3.OperationalError:
                    pass  # Column already exists
        self.clean_corrupt_emails()
        logger.info("Database initialized at %s", self.db_path)

    def clean_corrupt_emails(self) -> None:
        """Delete malformed or HTML-escaped emails from contacts table."""
        pattern = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
        with self._connect() as conn:
            rows = conn.execute("SELECT id, email FROM contacts").fetchall()
            bad_ids: list[int] = []
            for row in rows:
                email = str(row["email"] or "")
                if (
                    "u003e" in email.lower()
                    or "u003c" in email.lower()
                    or "&gt" in email.lower()
                    or "&lt" in email.lower()
                    or "<" in email
                    or ">" in email
                    or not pattern.match(email)
                ):
                    bad_ids.append(int(row["id"]))

            if bad_ids:
                placeholders = ",".join("?" for _ in bad_ids)
                conn.execute(
                    f"DELETE FROM outreach_emails WHERE contact_id IN ({placeholders})",
                    bad_ids,
                )
                conn.execute(f"DELETE FROM contacts WHERE id IN ({placeholders})", bad_ids)
                logger.info("Cleaned %d corrupt contact emails", len(bad_ids))

    # â”€â”€ Companies â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def add_company(
        self,
        name: str,
        website: str,
        description: str = "",
        industry: str = "",
        location: str = "",
        is_hiring: bool = False,
        yc_slug: str = "",
    ) -> Optional[int]:
        """Insert a company. Returns id or None if duplicate."""
        with self._connect() as conn:
            try:
                cursor = conn.execute(
                    "INSERT OR IGNORE INTO companies (name, website, description, industry, location, is_hiring, yc_slug) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (name, website, description, industry, location, int(is_hiring), yc_slug),
                )
                if cursor.rowcount == 0:
                    logger.debug("Company already exists: %s", website)
                    return None
                logger.info("Added company: %s", name)
                return cursor.lastrowid
            except sqlite3.Error:
                logger.exception("Failed to add company: %s", name)
                return None

    def get_company_by_website(self, website: str) -> Optional[dict[str, Any]]:
        """Fetch a company by website URL."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM companies WHERE website = ?", (website,)
            ).fetchone()
            return dict(row) if row else None

    def get_company_by_name(self, name: str) -> Optional[dict[str, Any]]:
        """Fetch a company by case-insensitive exact name match."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM companies WHERE lower(name) = lower(?) LIMIT 1",
                (name.strip(),),
            ).fetchone()
            return dict(row) if row else None

    def get_all_companies(self) -> list[dict[str, Any]]:
        """Return all companies."""
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM companies").fetchall()
            return [dict(r) for r in rows]

    def get_companies_without_enrichment(self) -> list[dict[str, Any]]:
        """Return companies missing product_description."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM companies WHERE product_description IS NULL OR product_description = ''"
            ).fetchall()
            return [dict(r) for r in rows]

    def update_company_enrichment(
        self,
        company_id: int,
        mission: str = "",
        product_description: str = "",
        keywords: str = "",
        founder_name: str = "",
        is_hiring: bool = False,
    ) -> None:
        """Update enrichment fields for a company."""
        with self._connect() as conn:
            conn.execute(
                "UPDATE companies SET mission = ?, product_description = ?, keywords = ?, "
                "founder_name = ?, is_hiring = ? WHERE id = ?",
                (mission, product_description, keywords, founder_name, int(is_hiring), company_id),
            )

    def company_exists(self, website: str) -> bool:
        """Check if a company with this website already exists."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM companies WHERE website = ?", (website,)
            ).fetchone()
            return row is not None

    # â”€â”€ Contacts â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def add_contact(
        self,
        company_id: int,
        email: str,
        role: str = "",
        confidence_score: float = 0.5,
        source: str = "pattern",
    ) -> Optional[int]:
        """Insert a contact. Returns id or None if duplicate."""
        with self._connect() as conn:
            try:
                cursor = conn.execute(
                    "INSERT OR IGNORE INTO contacts (company_id, email, role, confidence_score, source) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (company_id, email, role, confidence_score, source),
                )
                if cursor.rowcount == 0:
                    logger.debug("Contact already exists: %s", email)
                    return None
                logger.info("Added contact: %s", email)
                return cursor.lastrowid
            except sqlite3.Error:
                logger.exception("Failed to add contact: %s", email)
                return None

    def get_contacts_for_company(self, company_id: int) -> list[dict[str, Any]]:
        """Return all contacts for a given company."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM contacts WHERE company_id = ? ORDER BY confidence_score DESC",
                (company_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_companies_without_contacts(self) -> list[dict[str, Any]]:
        """Return companies that have no contacts yet."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT c.* FROM companies c "
                "LEFT JOIN contacts ct ON c.id = ct.company_id "
                "WHERE ct.id IS NULL"
            ).fetchall()
            return [dict(r) for r in rows]

    # â”€â”€ Outreach Emails â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def add_email(
        self,
        contact_id: int,
        subject: str,
        body: str,
    ) -> Optional[int]:
        """Insert a pending outreach email."""
        with self._connect() as conn:
            try:
                cursor = conn.execute(
                    "INSERT INTO outreach_emails (contact_id, subject, body) "
                    "VALUES (?, ?, ?)",
                    (contact_id, subject, body),
                )
                logger.info("Created pending email for contact %d", contact_id)
                return cursor.lastrowid
            except sqlite3.Error:
                logger.exception("Failed to add email for contact %d", contact_id)
                return None

    def get_pending_emails(self) -> list[dict[str, Any]]:
        """Return all pending emails with contact and company info."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT oe.*, ct.email AS recipient_email, ct.company_id, "
                "c.name AS company_name "
                "FROM outreach_emails oe "
                "JOIN contacts ct ON oe.contact_id = ct.id "
                "JOIN companies c ON ct.company_id = c.id "
                "WHERE oe.status = 'pending' AND COALESCE(oe.send_attempts, 0) < 3"
            ).fetchall()
            return [dict(r) for r in rows]

    def increment_send_attempts(self, email_id: int) -> None:
        """Bump the SMTP send-attempt counter (used by the retry/backoff loop)."""
        with self._connect() as conn:
            conn.execute(
                "UPDATE outreach_emails SET send_attempts = COALESCE(send_attempts, 0) + 1 WHERE id = ?",
                (email_id,),
            )

    def update_email_status(
        self, email_id: int, status: str, sent_at: Optional[str] = None
    ) -> None:
        """Update the status of an outreach email."""
        with self._connect() as conn:
            if sent_at:
                conn.execute(
                    "UPDATE outreach_emails SET status = ?, sent_at = ? WHERE id = ?",
                    (status, sent_at, email_id),
                )
            else:
                conn.execute(
                    "UPDATE outreach_emails SET status = ? WHERE id = ?",
                    (status, email_id),
                )

    def get_email_status(self, email_id: int) -> Optional[str]:
        """Return the current status of an outreach email, or None if not found."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT status FROM outreach_emails WHERE id = ?", (email_id,)
            ).fetchone()
            return row["status"] if row else None

    def get_sent_today_count(self) -> int:
        """Count emails sent today."""
        today = date.today().isoformat()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) as cnt FROM outreach_emails "
                "WHERE status = 'sent' AND DATE(sent_at) = ?",
                (today,),
            ).fetchone()
            return row["cnt"] if row else 0

    def get_contacts_without_emails(self) -> list[dict[str, Any]]:
        """Return contacts that don't have any outreach emails yet, filtered by match_score."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT ct.*, c.name AS company_name, c.description, "
                "c.product_description, c.keywords, c.mission, "
                "c.founder_name, c.is_hiring, c.industry "
                "FROM contacts ct "
                "JOIN companies c ON ct.company_id = c.id "
                "LEFT JOIN outreach_emails oe ON ct.id = oe.contact_id "
                "WHERE oe.id IS NULL "
                "ORDER BY ct.confidence_score DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_all_contacted_emails(self) -> list[str]:
        """Return list of all email addresses we've contacted."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT ct.email FROM contacts ct "
                "JOIN outreach_emails oe ON ct.id = oe.contact_id "
                "WHERE oe.status IN ('sent', 'replied', 'interview', 'rejected')"
            ).fetchall()
            return [row["email"] for row in rows]

    def mark_reply(self, sender_email: str, status: str = "replied", reply_snippet: str = "") -> bool:
        """Mark outreach email based on sender email. Returns True if updated.

        Args:
            sender_email: The email address that replied.
            status: Status to set â€” 'replied', 'interview', or 'rejected'.
        """
        valid = {"replied", "interview", "rejected"}
        if status not in valid:
            raise ValueError(f"Invalid reply status: {status!r}. Must be one of {valid}")
        with self._connect() as conn:
            row = conn.execute(
                "SELECT oe.id FROM outreach_emails oe "
                "JOIN contacts ct ON oe.contact_id = ct.id "
                "WHERE ct.email = ? AND oe.status = 'sent'",
                (sender_email,),
            ).fetchone()
            if row:
                conn.execute(
                    "UPDATE outreach_emails SET status = ?, reply_snippet = ? WHERE id = ?",
                    (status, (reply_snippet or "")[:200], row["id"]),
                )
                logger.info("Marked reply from %s as %s", sender_email, status)
                return True
            return False

    def reset_stage(self, stage: str) -> None:
        """Wipe rows from a single pipeline stage ('emails'|'contacts'|'companies'|'all')."""
        table_by_stage = {
            "emails": "outreach_emails",
            "contacts": "contacts",
            "companies": "companies",
        }
        with self._connect() as conn:
            if stage == "all":
                conn.execute("DELETE FROM outreach_emails")
                conn.execute("DELETE FROM contacts")
                conn.execute("DELETE FROM companies")
                return
            table = table_by_stage[stage]
            conn.execute(f"DELETE FROM {table}")

    def get_export_rows(self) -> list[dict[str, Any]]:
        """Return a flat join of email + contact + company rows for CSV/JSON export."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT oe.id AS email_id, oe.status, oe.send_attempts, oe.subject, oe.body, oe.created_at, oe.sent_at, "
                "ct.email AS contact_email, ct.role, ct.source, c.name AS company_name, c.website AS company_website "
                "FROM outreach_emails oe "
                "JOIN contacts ct ON oe.contact_id = ct.id "
                "JOIN companies c ON ct.company_id = c.id "
                "ORDER BY oe.created_at DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    # â”€â”€ Statistics â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def get_stats(self) -> dict[str, Any]:
        """Return summary statistics."""
        with self._connect() as conn:
            companies = conn.execute("SELECT COUNT(*) as cnt FROM companies").fetchone()["cnt"]
            contacts = conn.execute("SELECT COUNT(*) as cnt FROM contacts").fetchone()["cnt"]

            status_counts: dict[str, int] = {}
            rows = conn.execute(
                "SELECT status, COUNT(*) as cnt FROM outreach_emails GROUP BY status"
            ).fetchall()
            for row in rows:
                status_counts[row["status"]] = row["cnt"]

            total_emails = sum(status_counts.values())

            return {
                "companies": companies,
                "contacts": contacts,
                "total_emails": total_emails,
                "pending": status_counts.get("pending", 0),
                "sent": status_counts.get("sent", 0),
                "replied": status_counts.get("replied", 0),
                "interview": status_counts.get("interview", 0),
                "rejected": status_counts.get("rejected", 0),
                "sent_today": self.get_sent_today_count(),
                "followups": conn.execute(
                    "SELECT COUNT(*) as cnt FROM outreach_emails WHERE is_followup = 1"
                ).fetchone()["cnt"],
                "hiring_companies": conn.execute(
                    "SELECT COUNT(*) as cnt FROM companies WHERE is_hiring = 1"
                ).fetchone()["cnt"],
            }

    # â”€â”€ Follow-ups â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def add_followup_email(
        self, contact_id: int, subject: str, body: str, followup_number: int = 1
    ) -> Optional[int]:
        """Insert a follow-up email."""
        with self._connect() as conn:
            try:
                cursor = conn.execute(
                    "INSERT INTO outreach_emails (contact_id, subject, body, is_followup, followup_number) "
                    "VALUES (?, ?, ?, 1, ?)",
                    (contact_id, subject, body, followup_number),
                )
                logger.info("Created follow-up #%d for contact %d", followup_number, contact_id)
                return cursor.lastrowid
            except sqlite3.Error:
                logger.exception("Failed to add follow-up for contact %d", contact_id)
                return None

    def get_contacts_for_followup(self, days: int = 5) -> list[dict[str, Any]]:
        """Return contacts whose last email was sent N+ days ago with no reply."""
        cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT ct.*, c.name AS company_name, c.description, "
                "c.product_description, c.keywords, c.mission, c.founder_name, "
                "oe.id AS last_email_id, oe.sent_at, oe.followup_number "
                "FROM contacts ct "
                "JOIN companies c ON ct.company_id = c.id "
                "JOIN outreach_emails oe ON ct.id = oe.contact_id "
                "WHERE oe.status = 'sent' AND oe.sent_at < ? "
                "AND ct.id NOT IN ("
                "  SELECT contact_id FROM outreach_emails WHERE status IN ('replied','interview','rejected')"
                ") "
                "AND ct.id NOT IN ("
                "  SELECT contact_id FROM outreach_emails WHERE status = 'pending'"
                ") "
                "GROUP BY ct.id "
                "HAVING oe.sent_at = MAX(oe.sent_at) "
                "ORDER BY oe.sent_at ASC",
                (cutoff,),
            ).fetchall()
            return [dict(r) for r in rows]

    # â”€â”€ Match scoring â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def update_contact_match_score(self, contact_id: int, match_score: float) -> None:
        """Update the tech match score for a contact."""
        with self._connect() as conn:
            conn.execute(
                "UPDATE contacts SET match_score = ? WHERE id = ?",
                (match_score, contact_id),
            )

    def count_subject_usage(self, subject: str) -> int:
        """Count how many outreach emails used (or used a 'Re:' variant of) this subject.

        Used by the generator to round-robin through subject lines.
        """
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM outreach_emails "
                "WHERE subject = ? OR subject = ?",
                (subject, f"Re: {subject}"),
            ).fetchone()
            return int(row["cnt"]) if row else 0

    def avg_match_score(self) -> float:
        """Return the average contact match_score (0.0 if no contacts)."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT AVG(match_score) AS avg_score FROM contacts WHERE match_score IS NOT NULL"
            ).fetchone()
            return float(row["avg_score"] or 0.0) if row else 0.0

    def count_high_match_contacts(self, threshold: float = 0.5) -> int:
        """Count contacts whose match_score exceeds the threshold."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM contacts WHERE match_score > ?",
                (threshold,),
            ).fetchone()
            return int(row["cnt"]) if row else 0

    # â”€â”€ Prompt fine-tuning (successful patterns) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def save_successful_pattern(self, email_id: int, company_name: str,
                                 industry: str, body_snippet: str,
                                 subject: str, word_count: int) -> Optional[int]:
        """Save a successful email pattern for future prompt fine-tuning."""
        with self._connect() as conn:
            try:
                cursor = conn.execute(
                    "INSERT OR IGNORE INTO successful_patterns "
                    "(email_id, company_name, industry, body_snippet, subject, word_count) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (email_id, company_name, industry, body_snippet, subject, word_count),
                )
                return cursor.lastrowid if cursor.rowcount > 0 else None
            except sqlite3.Error:
                logger.exception("Failed to save successful pattern")
                return None

    def prune_successful_patterns(self, keep: int = 50) -> int:
        """Trim the successful_patterns table to the N most recent rows.

        Keeps the table lean so the LLM prompt-builder doesn't drift toward
        stale, no-longer-representative examples. Returns rows deleted.
        """
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM successful_patterns").fetchone()
            total = int(row["cnt"]) if row else 0
            if total <= keep:
                return 0
            cursor = conn.execute(
                "DELETE FROM successful_patterns WHERE id NOT IN ("
                "  SELECT id FROM successful_patterns ORDER BY created_at DESC LIMIT ?"
                ")",
                (keep,),
            )
            deleted = cursor.rowcount
            logger.info("Pruned %d old successful_patterns rows (kept %d)", deleted, keep)
            return deleted

    def get_successful_patterns(self, limit: int = 10, industry: str = "") -> list[dict[str, Any]]:
        """Get successful email patterns, optionally filtered by industry."""
        with self._connect() as conn:
            if industry:
                rows = conn.execute(
                    "SELECT * FROM successful_patterns WHERE industry = ? "
                    "ORDER BY created_at DESC LIMIT ?",
                    (industry, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM successful_patterns ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [dict(r) for r in rows]

    def extract_and_save_successful_emails(self) -> int:
        """Analyze replied emails and save their patterns. Returns count saved."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT oe.id, oe.body, oe.subject, c.name AS company_name, c.industry "
                "FROM outreach_emails oe "
                "JOIN contacts ct ON oe.contact_id = ct.id "
                "JOIN companies c ON ct.company_id = c.id "
                "WHERE oe.status IN ('replied', 'interview') "
                "AND oe.id NOT IN (SELECT email_id FROM successful_patterns)"
            ).fetchall()

        saved = 0
        for row in rows:
            row = dict(row)
            # Extract just the email body (before signature)
            body = row["body"]
            sig_idx = body.find("\nBest,")
            snippet = body[:sig_idx].strip() if sig_idx > 0 else body.strip()
            word_count = len(snippet.split())

            result = self.save_successful_pattern(
                email_id=row["id"],
                company_name=row["company_name"],
                industry=row.get("industry", ""),
                body_snippet=snippet,
                subject=row.get("subject", ""),
                word_count=word_count,
            )
            if result:
                saved += 1

        if saved:
            logger.info("Saved %d new successful email patterns", saved)
        return saved

    # â”€â”€ Open/click tracking â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def set_email_tracking_id(self, email_id: int, tracking_id: str) -> None:
        """Set the tracking ID for an email."""
        with self._connect() as conn:
            conn.execute(
                "UPDATE outreach_emails SET tracking_id = ? WHERE id = ?",
                (tracking_id, email_id),
            )

    def record_email_open(self, tracking_id: str) -> bool:
        """Record an email open by tracking ID. Returns True if found."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, open_count FROM outreach_emails WHERE tracking_id = ?",
                (tracking_id,),
            ).fetchone()
            if row:
                now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                conn.execute(
                    "UPDATE outreach_emails SET open_count = ?, opened_at = COALESCE(opened_at, ?) WHERE id = ?",
                    (row["open_count"] + 1, now, row["id"]),
                )
                return True
            return False

    def record_link_click(self, tracking_id: str, link_name: str, original_url: str) -> bool:
        """Record a link click event."""
        with self._connect() as conn:
            # Find the email
            row = conn.execute(
                "SELECT id, click_count FROM outreach_emails WHERE tracking_id = ?",
                (tracking_id,),
            ).fetchone()
            if not row:
                return False
            try:
                conn.execute(
                    "INSERT INTO link_clicks (email_id, tracking_id, link_name, original_url) "
                    "VALUES (?, ?, ?, ?)",
                    (row["id"], tracking_id, link_name, original_url),
                )
                conn.execute(
                    "UPDATE outreach_emails SET click_count = ? WHERE id = ?",
                    (row["click_count"] + 1, row["id"]),
                )
                return True
            except sqlite3.Error:
                logger.exception("Failed to record link click")
                return False

    def get_email_by_tracking_id(self, tracking_id: str) -> Optional[dict[str, Any]]:
        """Get an email by its tracking ID."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM outreach_emails WHERE tracking_id = ?",
                (tracking_id,),
            ).fetchone()
            return dict(row) if row else None

    def get_tracking_stats(self) -> dict[str, Any]:
        """Get open and click tracking statistics."""
        with self._connect() as conn:
            total_sent = conn.execute(
                "SELECT COUNT(*) as cnt FROM outreach_emails WHERE status != 'pending'"
            ).fetchone()["cnt"]
            total_opened = conn.execute(
                "SELECT COUNT(*) as cnt FROM outreach_emails WHERE open_count > 0"
            ).fetchone()["cnt"]
            total_clicks = conn.execute(
                "SELECT COALESCE(SUM(click_count), 0) as cnt FROM outreach_emails"
            ).fetchone()["cnt"]
            unique_clickers = conn.execute(
                "SELECT COUNT(*) as cnt FROM outreach_emails WHERE click_count > 0"
            ).fetchone()["cnt"]

            return {
                "total_sent": total_sent,
                "total_opened": total_opened,
                "open_rate": total_opened / total_sent * 100 if total_sent > 0 else 0,
                "total_clicks": total_clicks,
                "unique_clickers": unique_clickers,
                "click_rate": unique_clickers / total_sent * 100 if total_sent > 0 else 0,
            }

    # â”€â”€ RAG: Company enrichment cache â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def save_company_embedding(self, company_id: int, full_text: str,
                                keywords_expanded: str = "") -> None:
        """Save or update company enrichment text for RAG."""
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO company_embeddings (company_id, full_text, keywords_expanded) "
                "VALUES (?, ?, ?)",
                (company_id, full_text, keywords_expanded),
            )

    def get_company_enrichment_text(self, company_id: int) -> Optional[str]:
        """Get the full enrichment text for a company."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT full_text FROM company_embeddings WHERE company_id = ?",
                (company_id,),
            ).fetchone()
            return row["full_text"] if row else None

