import logging
from typing import Any

import requests

logger = logging.getLogger(__name__)


def find_emails_apollo(domain: str, api_key: str) -> list[dict[str, Any]]:
    """Use Apollo API to find founder/engineering contacts by company domain."""
    if not api_key or not domain:
        return []
    try:
        resp = requests.post(
            "https://api.apollo.io/v1/mixed_people/search",
            headers={"Content-Type": "application/json", "Cache-Control": "no-cache"},
            json={
                "api_key": api_key,
                "q_organization_domains": domain,
                "page": 1,
                "per_page": 5,
                "person_titles": [
                    "founder",
                    "co-founder",
                    "ceo",
                    "cto",
                    "head of engineering",
                    "vp engineering",
                ],
            },
            timeout=15,
        )
        if resp.status_code != 200:
            logger.warning("Apollo search returned %d for %s", resp.status_code, domain)
            return []

        people = resp.json().get("people", [])
        results: list[dict[str, Any]] = []
        for person in people[:2]:
            email = str(person.get("email") or "").strip().lower()
            if not email or email == "email_not_unlocked@domain.com":
                continue
            title = str(person.get("title") or "")
            results.append(
                {
                    "email": email,
                    "confidence": 0.85,
                    "role": title,
                    "name": str(person.get("name") or ""),
                    "is_priority": True,
                    "source": "apollo",
                }
            )
        return results
    except Exception as exc:
        logger.warning("Apollo lookup failed for %s: %s", domain, exc)
        return []
