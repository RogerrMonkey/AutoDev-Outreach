import logging
import random
import re
from typing import Any, Optional

import requests

from auto_outreach.config import Config
from auto_outreach.tracker.database import OutreachDB

logger = logging.getLogger(__name__)

# ── Banned phrases that make emails sound robotic/generic ──────
BANNED_PHRASES = [
    "i came across",
    "i stumbled upon",
    "i'm reaching out",
    "i am reaching out",
    "i'm passionate about",
    "i am passionate about",
    "i'd love to connect",
    "i would love to connect",
    "i believe i'd be a great fit",
    "i believe i would be a great fit",
    "touching base",
    "circle back",
    "synergy",
    "value proposition",
    "game changer",
    "game-changer",
    "revolutionary",
    "cutting-edge",
    "cutting edge",
    "leverage my skills",
    "leverage my experience",
    "align with my",
    "aligns with my",
    "i'm confident",
    "i am confident",
    "dynamic team",
    "fast-paced environment",
    "exciting opportunity",
    "really impressed",
    "deeply impressed",
    "thrilled to",
    "i'm excited to",
    "i am excited to",
    "eager to",
    "highly motivated",
    "strong background",
    "extensive experience",
    "proven track record",
    "hit the ground running",
    "mutually beneficial",
    "take the next step",
    "please find attached",
    "attached herewith",
    "per my last email",
    "dear hiring manager",
    "to whom it may concern",
    "thought leader",
    "micro-contribution",
    "pitch in",
    "contribute to your",
    "help build",
    "small demo",
    "small component",
    "interested in contributing",
]

# ── Few-shot examples for different email styles ──────────────
FEW_SHOT_EXAMPLES = [
    """--- EXAMPLE 1 (Direct application style) ---
Company: StreamGrid (real-time video infrastructure)

Hi,

I'm a full-stack engineer who's built real-time dashboards with React and WebSocket — one of my projects handles live event ticketing with QR validation for 500+ concurrent users. StreamGrid's latency challenges are the kind of problem I enjoy solving. I've attached my resume — happy to chat if there's a fit on your team.""",

    """--- EXAMPLE 2 (Problem-solver style) ---
Company: DataLoop (ML data pipeline platform)

Hi,

Your data pipeline tooling caught my attention — I recently built a smart contract vulnerability detector that parses complex code structures, which is similar pattern matching work. I work across React, Node.js, and Python, and I'm looking for a role where I can tackle tough engineering problems. My resume is attached — would love to talk if you're hiring.""",

    """--- EXAMPLE 3 (Concise and confident) ---
Company: FinApp (embedded lending API)

Hi,

I'm a final year CS student shipping production-grade full-stack apps — React + Node.js + MongoDB with real-time features. Your embedded lending product needs solid frontend work and I'd be a good fit. Resume attached, let me know if it makes sense to chat.""",
]

# Keep backward-compatible alias
FEW_SHOT_EXAMPLE = FEW_SHOT_EXAMPLES[0]


class EmailGenerator:
    """Generate personalized cold emails using GitHub Models API or Ollama."""

    MAX_RETRIES = 3

    def __init__(self, config: Config, db: OutreachDB):
        self.config = config
        self.db = db

    def generate_all(self) -> int:
        """Generate emails for all contacts without pending/sent emails. Returns count generated."""
        # Extract successful patterns from replied emails for fine-tuning
        self.db.extract_and_save_successful_emails()

        contacts = self.db.get_contacts_without_emails()

        # Filter by match_score threshold if enabled
        threshold = self.config.match_threshold
        if threshold > 0:
            before = len(contacts)
            contacts = [c for c in contacts if c.get("match_score", 0) >= threshold]
            logger.info("Match filter (>=%.2f): %d→%d contacts", threshold, before, len(contacts))

        logger.info("Generating emails for %d contacts", len(contacts))

        generated = 0
        for contact in contacts:
            success = self.generate(contact)
            if success:
                generated += 1

        logger.info("Generation complete: %d emails created", generated)
        return generated

    def generate(self, contact: dict[str, Any]) -> bool:
        """Generate and store a personalized email for one contact. Returns True on success."""
        company_name = contact.get("company_name", "Unknown")
        description = contact.get("description", "") or ""
        product = contact.get("product_description", "") or description
        keywords = contact.get("keywords", "") or ""
        founder_name = contact.get("founder_name", "") or ""
        is_hiring = contact.get("is_hiring", False)
        company_id = contact.get("company_id", 0)
        industry = contact.get("industry", "") or ""

        prompt = self._build_prompt(company_name, product, keywords, founder_name, is_hiring,
                                     company_id=company_id, industry=industry)

        # Generate with retry if banned phrases detected
        body = None
        for attempt in range(1, self.MAX_RETRIES + 1):
            raw = self._call_llm(prompt)

            if not raw:
                logger.warning("Failed to generate email for %s (attempt %d)", company_name, attempt)
                continue

            cleaned = self._clean_output(raw)

            if not self._validate_output(cleaned, company_name):
                logger.warning("Generated email failed validation for %s (attempt %d)", company_name, attempt)
                continue

            banned = self._find_banned_phrases(cleaned)
            if banned:
                logger.info("Banned phrases in email for %s (attempt %d): %s — retrying", company_name, attempt, banned)
                continue

            body = cleaned
            break

        if not body:
            logger.warning("All %d attempts failed for %s", self.MAX_RETRIES, company_name)
            return False

        # Personalise greeting with founder name
        body = self._apply_greeting(body, founder_name)

        # Apply human-like variation
        body = self._humanize(body)

        body = self._append_signature(body)

        subject = random.choice(self.config.subject_lines)

        email_id = self.db.add_email(
            contact_id=contact["id"],
            subject=subject,
            body=body,
        )

        if email_id:
            logger.info("Generated email for %s (%s)", company_name, contact["email"])
            return True
        return False

    # ── Follow-up generation ───────────────────────────────────

    def generate_followups(self) -> int:
        """Generate follow-up emails for contacts with no reply. Returns count generated."""
        candidates = self.db.get_contacts_for_followup(days=self.config.followup_days)
        logger.info("Found %d contacts eligible for follow-up", len(candidates))

        generated = 0
        for contact in candidates:
            prev_number = contact.get("followup_number", 0)
            next_number = prev_number + 1

            if next_number > self.config.followup_max:
                logger.debug("Skipping %s — max follow-ups reached", contact["email"])
                continue

            success = self._generate_followup(contact, next_number)
            if success:
                generated += 1

        logger.info("Follow-up generation complete: %d emails created", generated)
        return generated

    def _generate_followup(self, contact: dict[str, Any], followup_number: int) -> bool:
        """Generate a follow-up email for a contact."""
        company_name = contact.get("company_name", "Unknown")
        product = contact.get("product_description", "") or contact.get("description", "")
        founder_name = contact.get("founder_name", "") or ""

        prompt = self._build_followup_prompt(company_name, product, followup_number)
        body = self._call_llm(prompt)

        if not body:
            return False

        body = self._clean_output(body)
        if not self._validate_output(body, company_name):
            return False

        body = self._apply_greeting(body, founder_name)
        body = self._humanize(body)
        body = self._append_signature(body)

        subject = f"Re: {random.choice(self.config.subject_lines)}"

        email_id = self.db.add_followup_email(
            contact_id=contact["id"],
            subject=subject,
            body=body,
            followup_number=followup_number,
        )

        if email_id:
            logger.info("Generated follow-up #%d for %s", followup_number, company_name)
            return True
        return False

    # ── Prompts ────────────────────────────────────────────────

    def _build_prompt(self, company_name: str, product: str, keywords: str,
                      founder_name: str = "", is_hiring: bool = False,
                      company_id: int = 0, industry: str = "") -> str:
        """Build a high-quality LLM prompt with fine-tuning from successful emails and RAG data."""
        skills = ", ".join(self.config.candidate_skills)
        projects = "\n".join(f"  - {p}" for p in self.config.candidate_projects)

        # Pick a random few-shot example for variety
        example = random.choice(FEW_SHOT_EXAMPLES)

        # ── Fine-tuning: inject successful patterns as additional examples ──
        successful_example = ""
        patterns = self.db.get_successful_patterns(limit=5, industry=industry)
        if not patterns:
            patterns = self.db.get_successful_patterns(limit=3)
        if patterns:
            pattern = random.choice(patterns)
            successful_example = f"""

--- EXAMPLE (Previously successful — this email got a reply) ---
Company: {pattern['company_name']}

{pattern['body_snippet']}"""

        # ── RAG: get deeper company context if available ──
        rag_context = ""
        if company_id:
            enrichment_text = self.db.get_company_enrichment_text(company_id)
            if enrichment_text:
                # Truncate to avoid prompt bloat
                rag_context = f"\nAdditional company context: {enrichment_text[:300]}"

        # Find matching skills
        matching = self._find_matching_skills(keywords)
        skill_note = ""
        if matching:
            skill_note = f"\nSkills that match their stack: {', '.join(matching)}. Emphasize these."

        hiring_note = "\nThis company is actively hiring — mention you're looking for a role." if is_hiring else ""

        return f"""Write a cold email from a developer looking for a job/internship at a company. 60-100 words max. The email should sound confident, specific, and human — like a real developer wrote it, not a template.

{example}{successful_example}

Now write one for:

Company: {company_name}
What they build: {product[:200]}
Tech stack: {keywords or 'not specified'}{rag_context}{hiring_note}{skill_note}

About the candidate:
- Role: {self.config.candidate_role}
- Skills: {skills}
- Key projects:
{projects}

Rules:
- Start with "Hi," — conversational, not formal
- Briefly show you understand what the company builds (1 sentence, use ONLY the facts above)
- Connect YOUR background to THEIR work — mention a relevant project or skill that proves you can do the job
- End with a clear ask: you've attached your resume and want to talk if there's a fit
- Sound like a confident developer, NOT someone begging for an opportunity
- Do NOT use any of these phrases: "I came across", "I'm reaching out", "I'm passionate", "excited to", "really impressed", "cutting-edge", "micro-contribution", "pitch in", "small demo"
- Do NOT invent facts about the company or your skills
- Do NOT include a sign-off, name, or signature — ONLY the email body
- Every email must be unique — vary sentence structure and word choice"""

    def _build_followup_prompt(self, company_name: str, product: str,
                                followup_number: int) -> str:
        """Build prompt for a follow-up email."""
        tone = "friendly" if followup_number == 1 else "brief"
        return f"""Write a {tone} follow-up email (follow-up #{followup_number}). Keep it under 50 words.

Company: {company_name}
What they do: {product[:150]}

Requirements:
- Start with "Hi,"
- Reference your previous email naturally
- Restate interest in joining the team briefly
- Ask if there's a good time to chat
- Be respectful of their time
- Sound confident, not desperate
- Do NOT use generic phrases like "I'm reaching out", "circle back", "touching base", "following up on my previous email"
- Do NOT include any sign-off, closing, or name
- Write ONLY the email body"""

    def _find_matching_skills(self, keywords_str: str) -> list[str]:
        """Find candidate skills that appear in company keywords."""
        if not keywords_str:
            return []
        company_kw = {kw.strip().lower() for kw in keywords_str.split(",") if kw.strip()}
        return [s for s in self.config.candidate_skills if s.lower() in company_kw]

    def _call_llm(self, prompt: str) -> Optional[str]:
        """Route to the configured LLM provider."""
        if self.config.llm_provider == "github":
            return self._call_github_models(prompt)
        return self._call_ollama(prompt)

    def _call_github_models(self, prompt: str) -> Optional[str]:
        """Call the GitHub Models API (OpenAI-compatible). Returns generated text or None."""
        token = self.config.github_models_token
        if not token:
            logger.error("GITHUB_MODELS_TOKEN not set in .env")
            return None

        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.config.github_models_model,
            "messages": [
                {"role": "system", "content": "You write short, personalized job application emails for a developer. Each email must sound like a real person wrote it — confident, specific, and natural. Never use buzzwords or generic phrases. Output ONLY the email body text, nothing else."},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.8,
            "max_tokens": 250,
        }

        try:
            response = requests.post(
                self.config.github_models_endpoint,
                headers=headers,
                json=payload,
                timeout=self.config.github_models_timeout,
            )
            response.raise_for_status()
            data = response.json()
            choices = data.get("choices", [])
            if choices:
                return choices[0].get("message", {}).get("content", "")
            return None
        except requests.ConnectionError:
            logger.error("Cannot connect to GitHub Models API at %s", self.config.github_models_endpoint)
            return None
        except requests.RequestException:
            logger.exception("GitHub Models API error")
            return None

    def _call_ollama(self, prompt: str) -> Optional[str]:
        """Call the Ollama API. Returns generated text or None."""
        payload = {
            "model": self.config.ollama_model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "num_predict": 200,
                "temperature": 0.7,
            },
        }

        try:
            response = requests.post(
                self.config.ollama_endpoint,
                json=payload,
                timeout=self.config.ollama_timeout,
            )
            response.raise_for_status()
            data = response.json()
            return data.get("response", "")
        except requests.ConnectionError:
            logger.error(
                "Cannot connect to Ollama at %s. Is Ollama running?",
                self.config.ollama_endpoint,
            )
            return None
        except requests.RequestException:
            logger.exception("Ollama API error")
            return None

    @staticmethod
    def _apply_greeting(body: str, founder_name: str) -> str:
        """Replace generic 'Hi,' with personalised greeting if founder name is known."""
        if not founder_name:
            return body
        first_name = founder_name.split()[0]
        body = re.sub(r"^Hi(?:\s+there)?\s*,", f"Hi {first_name},", body, count=1)
        return body

    @staticmethod
    def _clean_output(text: str) -> str:
        """Clean up LLM output artifacts."""
        text = text.strip()

        lines = text.split("\n")
        cleaned_lines = []
        for line in lines:
            lower = line.strip().lower()
            # Skip common LLM preamble lines
            if lower.startswith(("subject:", "re:", "here is", "here's")):
                continue
            if lower.startswith(("---", "***", "===")):
                continue
            # Stop at prompt echo-back
            if lower.startswith(("write a", "create a", "company:", "requirements:")):
                break
            # Skip LLM meta-commentary (parenthetical notes about the email)
            if re.match(r'^\s*\((?:note|no signature|i\'ve kept|this email|word count)', lower):
                continue
            # Skip standalone meta-commentary lines
            if re.match(r'^\s*(?:note:|i\'ve kept|let me know if you)', lower) and 'call' not in lower:
                continue
            cleaned_lines.append(line)

        text = "\n".join(cleaned_lines).strip()

        if text.startswith('"') and text.endswith('"'):
            text = text[1:-1].strip()

        # Remove sign-off blocks (with or without trailing content)
        text = re.sub(
            r'\n\s*(Best( regards?)?,?|Sincerely,?|Cheers,?|Thank you,?|Thanks,?|Regards,?|Warm regards,?|Looking forward[^,\n]*,?)(\s*\n.*)?$',
            '',
            text,
            flags=re.DOTALL,
        ).strip()
        text = re.sub(r'\n\s*\[.*?\]\s*$', '', text).strip()

        # Remove trailing meta-commentary block (LLM explaining what it did)
        text = re.sub(
            r'\n\s*(?:Note:?|\(Note:?).*$',
            '',
            text,
            flags=re.DOTALL | re.IGNORECASE,
        ).strip()

        # Remove orphan short questions like "Can I help?" at the end
        text = re.sub(r'\n\s*.{1,20}\?\s*$', '', text).strip()

        return text

    @staticmethod
    def _find_banned_phrases(body: str) -> list[str]:
        """Check email body for banned generic phrases. Returns list of found phrases."""
        body_lower = body.lower()
        return [phrase for phrase in BANNED_PHRASES if phrase in body_lower]

    @staticmethod
    def _humanize(body: str) -> str:
        """Apply subtle human-like variation to the email text."""
        # Randomly apply contractions to sound more natural
        contraction_map = [
            (r"\bI would\b", "I'd"),
            (r"\bI have\b", "I've"),
            (r"\bI will\b", "I'll"),
            (r"\bit is\b", "it's"),
            (r"\bthat is\b", "that's"),
            (r"\bdo not\b", "don't"),
            (r"\bcannot\b", "can't"),
            (r"\bwould not\b", "wouldn't"),
            (r"\bcould not\b", "couldn't"),
        ]
        for pattern, replacement in contraction_map:
            # Apply each contraction with 70% probability for natural randomness
            if random.random() < 0.7:
                body = re.sub(pattern, replacement, body, count=1, flags=re.IGNORECASE)

        return body

    @staticmethod
    def _validate_output(body: str, company_name: str) -> bool:
        """Validate the generated email meets requirements."""
        if not body or len(body) < 20:
            return False
        word_count = len(body.split())
        if word_count > 200:
            return False
        return True

    def _append_signature(self, body: str) -> str:
        """Append the candidate's signature block."""
        sig_parts = [
            f"\nBest,\n{self.config.sender_name or self.config.candidate_name}",
        ]

        if self.config.github_url:
            sig_parts.append(f"GitHub: {self.config.github_url}")
        if self.config.portfolio_url:
            sig_parts.append(f"Portfolio: {self.config.portfolio_url}")
        if self.config.resume_url:
            sig_parts.append(f"Resume: {self.config.resume_url}")
        if self.config.linkedin_url:
            sig_parts.append(f"LinkedIn: {self.config.linkedin_url}")
        if self.config.phone:
            sig_parts.append(f"Phone: {self.config.phone}")

        return body.rstrip() + "\n" + "\n".join(sig_parts)
