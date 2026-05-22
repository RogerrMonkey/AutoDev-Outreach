"""Classify email replies as positive, neutral, or rejection.

Uses keyword-based classification (Naive Bayes style) to categorize
incoming replies and automatically update outreach status.
No external ML libraries needed â€” simple and effective.
"""

import logging
import re
from typing import Optional

logger = logging.getLogger(__name__)

# â”€â”€ Keyword patterns for classification â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

# Positive signals (likely interview / interested)
POSITIVE_PATTERNS = [
    r"\binterview\b",
    r"\bschedule\b",
    r"\bcalendar\b",
    r"\bcalendly\b",
    r"\blet'?s\s+(chat|talk|connect|meet)\b",
    r"\bwould\s+love\s+to\s+(chat|talk|connect|meet)\b",
    r"\bwe'?d\s+like\s+to\b",
    r"\bgreat\s+fit\b",
    r"\bgood\s+fit\b",
    r"\bimpressed\b",
    r"\binterested\s+in\s+(your|you)\b",
    r"\breview(ed|ing)?\s+your\s+resume\b",
    r"\bplease\s+(send|share|provide)\b",
    r"\bopen\s+position\b",
    r"\bjoin\s+us\b",
    r"\bwelcome\s+to\b",
    r"\bnext\s+step\b",
    r"\bnext\s+round\b",
    r"\bassessment\b",
    r"\bcoding\s+(challenge|test|exercise)\b",
    r"\btechnical\s+(screen|interview|round)\b",
    r"\bphone\s+screen\b",
    r"\bbook\s+a\s+(time|slot|call)\b",
    r"\bavailable\s+(for|to)\b",
    r"\bgithub|portfolio|linkedin\b.*\blook\b",
    r"\bforward(ing)?\s+your\s+(resume|application|profile)\b",
    r"\bshared\s+your\s+(resume|profile)\b",
]

# Rejection signals
REJECTION_PATTERNS = [
    r"\bunfortunately\b",
    r"\bregret\s+to\b",
    r"\bnot\s+(a\s+)?fit\b",
    r"\bno(t)?\s+(?:have\s+)?(?:any\s+)?(?:open(ings?)?|positions?|roles?|opportunit)",
    r"\bdon'?t\s+have\s+(?:any\s+)?(?:open(ings?)?|positions?|roles?)",
    r"\bnot\s+(?:currently\s+)?hiring\b",
    r"\bnot\s+(?:currently\s+)?looking\b",
    r"\bdeclined?\b",
    r"\bpassed?\b",
    r"\bwon'?t\s+be\s+(moving|proceeding)\b",
    r"\bchosen\s+(?:not\s+to|another)\b",
    r"\bother\s+candidates\b",
    r"\bmoved?\s+forward\s+with\s+(?:another|other)\b",
    r"\bdo\s+not\s+(?:contact|email|reach)\b",
    r"\bunsubscribe\b",
    r"\bremove\s+(?:me|my|from)\b",
    r"\bstop\s+(?:emailing|contacting|sending)\b",
    r"\bno\s+longer\b",
    r"\bfreeze\b.*\bhiring\b",
    r"\bhiring\s+freeze\b",
    r"\bposition\s+(?:has\s+been\s+)?filled\b",
    r"\bfilled\s+the\s+(?:position|role)\b",
]

# Auto-reply / neutral signals
NEUTRAL_PATTERNS = [
    r"\bout\s+of\s+(?:the\s+)?office\b",
    r"\booo\b",
    r"\bon\s+(?:vacation|leave|holiday|pto)\b",
    r"\bauto[\s-]?reply\b",
    r"\bautomatic\s+(?:reply|response)\b",
    r"\bwill\s+(?:get\s+back|respond|reply)\b.*\b(soon|later|return)\b",
    r"\bthank\s+you\s+for\s+(?:your\s+)?(?:email|interest|reaching)\b",
    r"\breceived\s+your\b",
    r"\bkeep\s+(?:you|your)\s+(?:resume|application|profile)\s+on\s+file\b",
    r"\bno\s+(?:suitable\s+)?openings?\s+(?:at\s+)?(?:this|the)\s+(?:time|moment)\b",
    # Patterns previously hard-coded in monitor.py â€” keep parity.
    r"\baway\s+from\s+my\s+desk\b",
    r"\bwill\s+respond\s+when\s+i\s+return\b",
]


def classify_reply(subject: str, body: str) -> str:
    """Classify an email reply.

    Returns one of: "positive", "rejection", "neutral"
    """
    # Combine subject and body for analysis
    text = f"{subject} {body}".lower()

    positive_score = _score_patterns(text, POSITIVE_PATTERNS)
    rejection_score = _score_patterns(text, REJECTION_PATTERNS)
    neutral_score = _score_patterns(text, NEUTRAL_PATTERNS)

    # Log scores for debugging
    logger.debug("Reply classification scores â€” positive: %d, rejection: %d, neutral: %d",
                 positive_score, rejection_score, neutral_score)

    # Decision logic
    if positive_score > rejection_score and positive_score > neutral_score:
        return "positive"
    if rejection_score > positive_score:
        return "rejection"
    if neutral_score > 0:
        return "neutral"

    # Default to neutral if ambiguous
    return "neutral"


def classify_to_status(subject: str, body: str) -> str:
    """Classify a reply and return the corresponding outreach status.

    Returns: "interview" for positive, "rejected" for rejection, "replied" for neutral.
    """
    classification = classify_reply(subject, body)
    status_map = {
        "positive": "interview",
        "rejection": "rejected",
        "neutral": "replied",
    }
    return status_map[classification]


def _score_patterns(text: str, patterns: list[str]) -> int:
    """Count how many patterns match in the text."""
    score = 0
    for pattern in patterns:
        if re.search(pattern, text, re.IGNORECASE):
            score += 1
    return score


class ReplyClassifier:
    """Class wrapper around the keyword-based reply classifier.

    The functional API (`classify_reply` / `classify_to_status`) is the
    canonical interface; this class exists so callers (e.g. ReplyMonitor)
    can hold a single instance and call `classify(body)` ergonomically.
    """

    def classify(self, body: str, subject: str = "") -> str:
        """Return one of: 'positive', 'rejection', 'neutral'."""
        return classify_reply(subject, body)

    def classify_to_status(self, body: str, subject: str = "") -> str:
        """Return outreach DB status: 'interview' | 'rejected' | 'replied'."""
        return classify_to_status(subject, body)

