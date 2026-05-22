import logging
from typing import Any

import requests

logger = logging.getLogger(__name__)


def find_emails_hunter(domain: str, api_key: str) -> list[dict[str, Any]]:
    """Use Hunter domain search to find likely personal emails."""
    if not api_key or not domain:
        return []
    try:
        resp = requests.get(
            "https://api.hunter.io/v2/domain-search",
            params={
                "domain": domain,
                "api_key": api_key,
                "limit": 5,
                "type": "personal",
            },
            timeout=10,
        )
        if resp.status_code != 200:
            return []
        data = resp.json().get("data", {})
        emails: list[dict[str, Any]] = []
        for item in data.get("emails", []):
            value = str(item.get("value") or "").strip().lower()
            if not value:
                continue
            position = str(item.get("position") or "")
            position_l = position.lower()
            priority_roles = ["founder", "co-founder", "ceo", "cto", "engineer", "developer", "head of"]
            is_priority = any(role in position_l for role in priority_roles)
            confidence = float(item.get("confidence", 50)) / 100.0
            emails.append(
                {
                    "email": value,
                    "confidence": confidence,
                    "role": position,
                    "is_priority": is_priority,
                    "source": "hunter",
                }
            )
        emails.sort(key=lambda x: (not bool(x.get("is_priority")), -float(x.get("confidence", 0.0))))
        return emails[:2]
    except Exception as exc:
        logger.warning("Hunter.io lookup failed for %s: %s", domain, exc)
        return []
