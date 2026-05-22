import re
from urllib.parse import urlparse
import html

EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
STRICT_EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def normalize_url(url: str) -> str:
    """Normalize a URL by forcing https and lowercasing the domain."""
    value = (url or "").strip()
    if not value:
        return ""
    if not value.startswith(("http://", "https://")):
        value = "https://" + value
    parsed = urlparse(value)
    domain = parsed.netloc.lower().replace("www.", "", 1)
    return f"https://{domain}".rstrip("/")


def extract_domain(url: str) -> str:
    """Extract a lowercased domain from a URL-like string."""
    parsed = urlparse((url or "").strip())
    domain = parsed.netloc or parsed.path
    if domain.startswith("www."):
        domain = domain[4:]
    return domain.lower().strip("/")


def extract_emails_from_html(html: str) -> list[str]:
    """Extract all email-like strings from raw HTML/text."""
    if not html:
        return []
    return list(set(EMAIL_PATTERN.findall(html)))


def sanitize_email(email: str) -> str | None:
    """Decode and normalize scraped email strings.

    Returns a lowercase valid email, or None when the value is corrupt.
    """
    if not email:
        return None
    value = html.unescape(email)
    value = value.strip().strip("><;& ")
    value = re.sub(r"^(?:u003e|u003c)+", "", value, flags=re.IGNORECASE)
    value = value.strip().strip("><;& ")
    if STRICT_EMAIL_PATTERN.match(value):
        return value.lower()
    return None
