import json
import logging
import random
import re
from typing import Any, Optional

import requests

from autodev_outreach.core.config import Config
from autodev_outreach.core.database import OutreachDB

logger = logging.getLogger(__name__)

# â”€â”€ Banned phrases that make emails sound robotic/generic â”€â”€â”€â”€â”€â”€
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
    "i noticed",
    "i wanted to reach out",
    "your innovative",
    "passionate about",
    "quick question",
    "hope this finds you",
    "i hope you're doing well",
    "i hope you are doing well",
    "i recently came across",
    "i stumbled upon",
]

# â”€â”€ Few-shot examples for different email styles â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
FEW_SHOT_EXAMPLES = [
    """--- EXAMPLE 1 (Direct application style) ---
Company: StreamGrid (real-time video infrastructure)

Hi,

I'm a full-stack engineer who's built real-time dashboards with React and WebSocket - one of my projects handles live event ticketing with QR validation for 500+ concurrent users. StreamGrid's latency challenges are the kind of problem I enjoy solving. I've attached my resume - happy to chat if there's a fit on your team.""",

    """--- EXAMPLE 2 (Problem-solver style) ---
Company: DataLoop (ML data pipeline platform)

Hi,

Your data pipeline tooling caught my attention - I recently built a smart contract vulnerability detector that parses complex code structures, which is similar pattern matching work. I work across React, Node.js, and Python, and I'm looking for a role where I can tackle tough engineering problems. My resume is attached - would love to talk if you're hiring.""",

    """--- EXAMPLE 3 (Concise and confident) ---
Company: FinApp (embedded lending API)

Hi,

I'm a final year CS student shipping production-grade full-stack apps - React + Node.js + MongoDB with real-time features. Your embedded lending product needs solid frontend work and I'd be a good fit. Resume attached, let me know if it makes sense to chat.""",
]

# Keep backward-compatible alias
FEW_SHOT_EXAMPLE = FEW_SHOT_EXAMPLES[0]


class EmailGenerator:
    """Generate personalized cold emails using local Ollama only."""

    MAX_RETRIES = 3
    def __init__(self, config: Config, db: OutreachDB):
        self.config = config
        self.db = db
        self._openrouter_model_override: Optional[str] = None
        self._nvidia_model_override: Optional[str] = None

    def generate_all(self, max_count: int = 0) -> int:
        """Generate emails for all contacts without pending/sent emails.

        Args:
            max_count: Stop after this many *successful* generations. ``0`` (default)
                means generate for every eligible contact. Used by the daily
                scheduled job to bound runtime per day.

        Returns the number of emails actually created.
        """
        # Extract successful patterns from replied emails for fine-tuning
        self.db.extract_and_save_successful_emails()

        contacts = self.db.get_contacts_without_emails()

        # Filter by match_score threshold if enabled
        threshold = self.config.match_threshold
        if threshold > 0:
            before = len(contacts)
            contacts = [c for c in contacts if c.get("match_score", 0) >= threshold]
            logger.info("Match filter (>=%.2f): %d->%d contacts", threshold, before, len(contacts))

        if max_count > 0:
            logger.info("Generating up to %d emails (eligible: %d contacts)", max_count, len(contacts))
        else:
            logger.info("Generating emails for %d contacts", len(contacts))

        generated = 0
        for contact in contacts:
            if max_count > 0 and generated >= max_count:
                logger.info("Reached --max cap (%d) - stopping early", max_count)
                break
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
                logger.info("Banned phrases in email for %s (attempt %d): %s - retrying", company_name, attempt, banned)
                continue

            body = cleaned
            break

        if not body:
            # Fallback: use template-based generation (no LLM needed)
            body = self._generate_from_template(
                company_name, product, keywords, founder_name, is_hiring,
            )
            if body:
                logger.info("Used template fallback for %s", company_name)
            else:
                logger.warning("All %d attempts + template fallback failed for %s",
                               self.MAX_RETRIES, company_name)
                return False

        # Personalise greeting with founder name
        body = self._apply_greeting(body, founder_name)

        # Apply human-like variation
        body = self._humanize(body)

        body = self._append_signature(body)

        subject = self._pick_subject(company_name)

        email_id = self.db.add_email(
            contact_id=contact["id"],
            subject=subject,
            body=body,
        )

        if email_id:
            logger.info("Generated email for %s (%s)", company_name, contact["email"])
            return True
        return False

    # â”€â”€ Follow-up generation â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def generate_followups(self) -> int:
        """Generate follow-up emails for contacts with no reply. Returns count generated."""
        candidates = self.db.get_contacts_for_followup(days=self.config.followup_days)
        logger.info("Found %d contacts eligible for follow-up", len(candidates))

        generated = 0
        for contact in candidates:
            prev_number = contact.get("followup_number", 0)
            next_number = prev_number + 1

            if next_number > self.config.followup_max:
                logger.debug("Skipping %s - max follow-ups reached", contact["email"])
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

        subject = f"Re: {self._pick_subject(company_name)}"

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

    # â”€â”€ Prompts â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _build_prompt(self, company_name: str, product: str, keywords: str,
                      founder_name: str = "", is_hiring: bool = False,
                      company_id: int = 0, industry: str = "") -> str:
        """Build a high-quality LLM prompt with fine-tuning from successful emails and RAG data."""
        skills = ", ".join(self.config.candidate_skills)
        projects = "\n".join(f"  - {p}" for p in self.config.candidate_projects)

        # Pick a random few-shot example for variety
        example = random.choice(FEW_SHOT_EXAMPLES)

        # â”€â”€ Fine-tuning: inject successful patterns as additional examples â”€â”€
        successful_example = ""
        patterns = self.db.get_successful_patterns(limit=5, industry=industry)
        if not patterns:
            patterns = self.db.get_successful_patterns(limit=3)
        if patterns:
            pattern = random.choice(patterns)
            successful_example = f"""

--- EXAMPLE (Previously successful - this email got a reply) ---
Company: {pattern['company_name']}

{pattern['body_snippet']}"""

        # â”€â”€ RAG: get deeper company context if available â”€â”€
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

        hiring_note = "\nThis company is actively hiring - mention you're looking for a role." if is_hiring else ""

        return f"""Write a cold email from a developer looking for a job/internship at a company. 60-100 words max. The email should sound confident, specific, and human - like a real developer wrote it, not a template.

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
- Start with "Hi," - conversational, not formal
- Reference something specific about what the company builds in the FIRST sentence after "Hi,"
- Do NOT start with "Hi," followed immediately by a generic statement - the second sentence MUST be company-specific (use the product/keywords above)
- Connect YOUR background to THEIR work - mention a relevant project or skill that proves you can do the job
- End with a clear ask: you've attached your resume and want to talk if there's a fit
- Sound like a confident developer, NOT someone begging for an opportunity
- Do NOT use any of these phrases: "I came across", "I noticed", "I stumbled upon", "I wanted to reach out", "I'm reaching out", "I'm passionate", "passionate about", "your innovative", "excited to", "really impressed", "cutting-edge", "quick question", "hope this finds you", "I hope you're doing well", "I recently came across", "micro-contribution", "pitch in", "small demo"
- Do NOT invent facts about the company or your skills
- Do NOT include a sign-off, name, or signature - ONLY the email body
- Every email must be unique - vary sentence structure and word choice"""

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

    def _pick_subject(self, company_name: str = "") -> str:
        """Pick the least-used subject line (round-robin), falling back to random.

        Substitutes ``{company}`` in the chosen template with ``company_name``
        when provided. Falls back to a clean fallback if the company name is
        missing (so subject lines that include ``{company}`` aren't sent with
        a literal placeholder).
        """
        subjects = list(self.config.subject_lines or [])
        if not subjects:
            return "Application - Full Stack Developer"

        try:
            counts = {s: self.db.count_subject_usage(s) for s in subjects}
            min_count = min(counts.values())
            least_used = [s for s in subjects if counts[s] == min_count]
            template = random.choice(least_used)
        except (AttributeError, Exception):  # pragma: no cover - defensive
            template = random.choice(subjects)

        return self._format_subject(template, company_name)

    @staticmethod
    def _format_subject(template: str, company_name: str) -> str:
        """Substitute ``{company}`` in a subject template; fall back if name is empty."""
        if "{company}" not in template:
            return template
        if company_name:
            return template.replace("{company}", company_name)
        # No company name available - pick a generic, non-templated alternative.
        return "Application - Full Stack Developer"

    def _call_llm(self, prompt: str) -> Optional[str]:
        """Route to configured LLM provider with full fallback chain.

        Provider priority: NVIDIA â†’ Grok â†’ OpenRouter â†’ Ollama â†’ (template fallback handled by caller)
        """
        provider = (self.config.llm_provider or "").strip().lower()

        # Build the ordered list of providers to try, starting from the configured one.
        chain_order = ["nvidia", "grok", "openrouter", "ollama"]
        if provider in chain_order:
            start = chain_order.index(provider)
            chain = chain_order[start:] + chain_order[:start]
        else:
            logger.warning("Unknown llm_provider '%s'; using default chain", provider)
            chain = chain_order

        dispatch = {
            "nvidia": (self._call_nvidia, bool(self.config.nvidia_api_key)),
            "grok": (self._call_grok, bool(self.config.grok_api_key)),
            "openrouter": (self._call_openrouter, bool(self.config.openrouter_api_key)),
            "ollama": (self._call_ollama, True),  # local; no key check
        }

        for name in chain:
            fn, has_key = dispatch[name]
            if not has_key:
                logger.debug("Skipping provider '%s' (no credentials)", name)
                continue
            response = fn(prompt)
            if response:
                return response
            logger.warning("Provider '%s' returned no response; trying next in chain", name)

        return None

    def _call_nvidia(self, prompt: str) -> Optional[str]:
        """Call NVIDIA NIM (OpenAI-compatible) with primary + fallback model.

        Uses the configured primary_model first; falls back to fallback_model on
        any failure or rate-limit response.
        """
        if not self.config.nvidia_api_key:
            logger.debug("NVIDIA_API_KEY is not set")
            return None

        url = self.config.nvidia_endpoint.rstrip("/") + "/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.config.nvidia_api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        primary = self._nvidia_model_override or self.config.nvidia_primary_model
        fallback = self.config.nvidia_fallback_model
        candidate_models = [primary]
        if fallback and fallback not in candidate_models:
            candidate_models.append(fallback)

        for model in candidate_models:
            payload = {
                "model": model,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "Return only the final email body text. Do not add markdown fences, "
                            "labels, signatures, or explanations."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.7,
                "max_tokens": 400,
                "stream": False,
            }
            try:
                resp = requests.post(url, headers=headers, json=payload, timeout=self.config.nvidia_timeout)
            except requests.RequestException:
                logger.exception("NVIDIA request error (model=%s)", model)
                continue

            if resp.status_code == 429 or resp.status_code >= 500:
                logger.warning("NVIDIA model '%s' rate-limited/server-error (HTTP %d)", model, resp.status_code)
                continue
            if resp.status_code >= 400:
                logger.warning("NVIDIA model '%s' returned HTTP %d: %s", model, resp.status_code, resp.text[:200])
                continue

            try:
                data = resp.json()
            except ValueError:
                logger.warning("NVIDIA returned non-JSON response")
                continue

            choices = data.get("choices") or []
            if not choices:
                continue
            content = choices[0].get("message", {}).get("content", "")
            if isinstance(content, list):
                content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
            content = str(content).strip()
            if not content:
                continue

            if model != primary:
                # Remember the working model so we don't re-fail on every call.
                self._nvidia_model_override = model
                logger.info("NVIDIA falling back to '%s' for subsequent requests", model)
            return self._clean_output(content)

        return None

    def _call_grok(self, prompt: str) -> Optional[str]:
        """Call Grok / xAI (OpenAI-compatible)."""
        if not self.config.grok_api_key:
            logger.debug("GROK_API_KEY is not set")
            return None

        url = self.config.grok_endpoint.rstrip("/") + "/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.config.grok_api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.config.grok_model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "Return only the final email body text. Do not add markdown fences, "
                        "labels, signatures, or explanations."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.7,
            "stream": False,
        }
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=self.config.grok_timeout)
        except requests.RequestException:
            logger.exception("Grok request error")
            return None

        if resp.status_code >= 400:
            logger.warning("Grok returned HTTP %d", resp.status_code)
            return None

        try:
            data = resp.json()
        except ValueError:
            return None

        choices = data.get("choices") or []
        if not choices:
            return None
        content = choices[0].get("message", {}).get("content", "")
        if isinstance(content, list):
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        content = str(content).strip()
        return self._clean_output(content) if content else None

    def _call_openrouter(self, prompt: str) -> Optional[str]:
        """Call OpenRouter chat completions and return the generated body text."""
        if not self.config.openrouter_api_key:
            logger.warning("OPENROUTER_API_KEY is not set")
            return None

        messages = [
            {
                "role": "system",
                "content": (
                    "Return only the final email body text. Do not add markdown fences, "
                    "labels, signatures, or explanations."
                ),
            },
            {
                "role": "user",
                "content": prompt,
            },
        ]

        headers = {
            "Authorization": f"Bearer {self.config.openrouter_api_key}",
            "Content-Type": "application/json",
        }

        primary_model = self._openrouter_model_override or self.config.openrouter_model
        candidate_models = [primary_model]

        # If the configured model is blocked by account privacy/guardrail policy,
        # try auto-selecting another free model from the account-visible model list.
        fallback_models = self._get_openrouter_fallback_models(headers)
        for model in fallback_models:
            if model not in candidate_models:
                candidate_models.append(model)

        last_error = ""
        for model_name in candidate_models:
            payload = {
                "model": model_name,
                "messages": messages,
                "stream": False,
                "temperature": 0.7,
            }

            data, error_message = self._post_openrouter(payload, headers)
            if not data:
                last_error = error_message or last_error
                # For non-policy errors, don't burn through all models.
                if error_message and "guardrail" not in error_message.lower() and "data policy" not in error_message.lower() and "no endpoints available" not in error_message.lower():
                    break
                continue

            if model_name != primary_model:
                self._openrouter_model_override = model_name
                logger.warning("OpenRouter model '%s' unavailable; using '%s' instead", primary_model, model_name)

            usage = data.get("usage", {})
            reasoning_tokens = (
                usage.get("reasoning_tokens")
                or usage.get("reasoningTokens")
                or usage.get("completion_tokens_details", {}).get("reasoning_tokens")
            )
            if reasoning_tokens is not None:
                logger.info("OpenRouter reasoning tokens: %s", reasoning_tokens)

            choices = data.get("choices") or []
            if not choices:
                return None

            message = choices[0].get("message", {})
            content = message.get("content", "")

            if isinstance(content, list):
                parts = []
                for item in content:
                    if isinstance(item, dict) and item.get("type") == "text":
                        parts.append(str(item.get("text", "")))
                content = "".join(parts)

            if not isinstance(content, str):
                content = str(content)

            return self._clean_output(content)

        if last_error:
            logger.error("OpenRouter request failed after model fallback attempts: %s", last_error)
        return None

    def _post_openrouter(self, payload: dict[str, Any], headers: dict[str, str]) -> tuple[Optional[dict[str, Any]], str]:
        """POST to OpenRouter and return (json_data, error_message)."""
        try:
            response = requests.post(
                self.config.openrouter_endpoint,
                headers=headers,
                json=payload,
                timeout=self.config.openrouter_timeout,
            )
            data = response.json()
            if response.status_code >= 400:
                error_message = str(data.get("error", {}).get("message", "")).strip()
                return None, error_message or f"HTTP {response.status_code}"
            return data, ""
        except requests.RequestException:
            logger.exception("OpenRouter API error")
            return None, "request exception"
        except ValueError:
            return None, "invalid JSON response"

    def _get_openrouter_fallback_models(self, headers: dict[str, str]) -> list[str]:
        """Get fallback OpenRouter models from account-visible list, preferring free models."""
        try:
            resp = requests.get("https://openrouter.ai/api/v1/models", headers=headers, timeout=self.config.openrouter_timeout)
            resp.raise_for_status()
            data = resp.json()
            items = data.get("data") or []
            if not isinstance(items, list):
                return []

            free_models = []
            others = []
            for item in items:
                if not isinstance(item, dict):
                    continue
                model_id = str(item.get("id", "")).strip()
                if not model_id:
                    continue
                if ":free" in model_id:
                    free_models.append(model_id)
                else:
                    others.append(model_id)

            # Keep this bounded to avoid too many failing attempts in one generation call.
            return (free_models[:4] + others[:1])
        except requests.RequestException:
            return []
        except ValueError:
            return []

    def _call_ollama(self, prompt: str) -> Optional[str]:
        """Call Ollama in JSON mode and return extracted body text."""
        json_prompt = (
            prompt
            + "\n\nReturn exactly valid JSON with this shape and nothing else: "
            + '{"body": "<email body, no sign-off, under 80 words>"}'
        )
        payload = {
            "model": self.config.ollama_model,
            "prompt": json_prompt,
            "stream": False,
            "format": "json",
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
            raw_response = data.get("response", "")
            try:
                result = json.loads(raw_response)
                if isinstance(result, dict):
                    body = str(result.get("body", "")).strip()
                    if body:
                        return body
            except json.JSONDecodeError:
                logger.debug("Ollama JSON parse failed, using clean-output fallback")
            return self._clean_output(raw_response)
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

    # â”€â”€ Template-based fallback (no LLM needed) â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def _generate_from_template(self, company_name: str, product: str,
                                 keywords: str, founder_name: str,
                                 is_hiring: bool) -> Optional[str]:
        """Generate a personalized email using templates when LLM is unavailable.

        Uses company signals (product, keywords, hiring status) to build
        a human-sounding email from randomized template components.
        """
        if not product and not keywords:
            return None  # Not enough data for a good template email

        # Matching skills for personalization
        matching = self._find_matching_skills(keywords)

        # Use product for openers, or fall back to keywords summary
        product_desc = product or keywords.split(",")[0].strip()

        # â”€â”€ Opening line (what the company does) â”€â”€
        # Every opener must be company-specific and avoid banned generic phrases.
        openers = [
            f"{company_name} is building {self._truncate(product_desc, 80)} - the kind of problem I want to work on.",
            f"Your work on {self._truncate(product_desc, 80)} is the sort of engineering I'm looking to join.",
            f"I've been following {company_name}'s work in {self._truncate(product_desc, 80)}.",
            f"{company_name}'s approach to {self._truncate(product_desc, 80)} stood out when I was researching teams to apply to.",
        ]

        # â”€â”€ Middle line (candidate connection) â”€â”€
        if matching:
            skill_str = ", ".join(matching[:3])
            connectors = [
                f"I've been working with {skill_str} and have hands-on experience building full-stack applications.",
                f"As a developer focused on {skill_str}, I've built projects involving similar technical challenges.",
                f"My recent work with {skill_str} maps well to what you're building.",
            ]
        else:
            connectors = [
                f"As a {self.config.candidate_role}, I've built projects that solve real technical challenges.",
                f"I've been shipping production applications as a {self.config.candidate_role}.",
                f"My background in {', '.join(self.config.candidate_skills[:3])} connects well to your work.",
            ]

        # â”€â”€ Project mention â”€â”€
        proj = random.choice(self.config.candidate_projects) if self.config.candidate_projects else ""
        if proj:
            project_lines = [
                f"One of my recent projects - {proj.split('-')[0].strip() if '-' in proj else proj.split(':')[0].strip() if ':' in proj else proj[:50]} - involved similar engineering work.",
                f"I recently built {proj.split('-')[0].strip() if '-' in proj else proj[:50]}, which shares some technical overlap with your product.",
            ]
        else:
            project_lines = [""]

        # â”€â”€ Hiring signal â”€â”€
        hiring_lines = [
            "I see you're hiring engineers right now and would like to be considered.",
            "Your open engineering roles look like a place I could contribute on day one.",
        ] if is_hiring else [""]

        # â”€â”€ CTA (call to action) â”€â”€
        ctas = [
            "I've attached my resume - happy to chat if there's a fit.",
            "My resume is attached. Would love to talk if you're looking for engineers.",
            "Resume attached - let me know if it makes sense to connect.",
        ]

        # â”€â”€ Assemble â”€â”€
        parts = [
            "Hi,",
            "",
            random.choice(openers),
            random.choice(connectors),
        ]
        proj_line = random.choice(project_lines)
        if proj_line:
            parts.append(proj_line)
        hiring_line = random.choice(hiring_lines)
        if hiring_line:
            parts.append(hiring_line)
        parts.append(random.choice(ctas))

        body = " ".join(parts[2:])  # Body text after greeting
        body = f"Hi,\n\n{body}"

        # Validate length (target 50-120 words)
        word_count = len(body.split())
        if word_count > 130:
            # Trim by removing project line
            parts_trimmed = [random.choice(openers), random.choice(connectors), random.choice(ctas)]
            body = f"Hi,\n\n{' '.join(parts_trimmed)}"

        return body

    @staticmethod
    def _truncate(text: str, max_len: int) -> str:
        """Truncate text to max_len chars, ending at a word boundary."""
        if len(text) <= max_len:
            return text.rstrip(".")
        truncated = text[:max_len].rsplit(" ", 1)[0]
        return truncated.rstrip(".,;:") + "..."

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

