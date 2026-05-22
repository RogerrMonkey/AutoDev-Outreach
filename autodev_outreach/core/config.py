import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

logger = logging.getLogger(__name__)


@dataclass
class Config:
    """Central configuration loaded from config.yaml + .env."""

    llm_provider: str = "nvidia"

    nvidia_endpoint: str = "https://integrate.api.nvidia.com/v1"
    nvidia_primary_model: str = "meta/llama-3.3-70b-instruct"
    nvidia_fallback_model: str = "meta/llama-3.1-8b-instruct"
    nvidia_timeout: int = 120
    nvidia_api_key: str = ""

    grok_endpoint: str = "https://api.x.ai/v1"
    grok_model: str = "grok-2-latest"
    grok_timeout: int = 120
    grok_api_key: str = ""

    openrouter_endpoint: str = "https://openrouter.ai/api/v1/chat/completions"
    openrouter_model: str = "minimax/minimax-m2.5:free"
    openrouter_timeout: int = 120
    openrouter_api_key: str = ""

    ollama_endpoint: str = "http://localhost:11434/api/generate"
    ollama_model: str = "llama3"
    ollama_timeout: int = 300

    smtp_server: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_use_tls: bool = True
    smtp_email: str = ""
    smtp_password: str = ""

    imap_server: str = "imap.gmail.com"
    imap_port: int = 993
    imap_use_ssl: bool = True
    imap_email: str = ""
    imap_password: str = ""

    scraper_max_companies: int = 50
    scraper_min_delay: int = 2
    scraper_max_delay: int = 5
    scraper_user_agent: str = "Mozilla/5.0 (compatible; AutoDevOutreach/1.0)"

    enrichment_timeout: int = 10
    enrichment_max_workers: int = 5
    enrichment_pages: list[str] = field(default_factory=lambda: ["/", "/about", "/product", "/careers"])

    email_finder_pages: list[str] = field(default_factory=lambda: ["/contact", "/about", "/team"])
    email_finder_patterns: list[str] = field(default_factory=lambda: [
        "founder@{domain}", "hello@{domain}", "contact@{domain}",
        "jobs@{domain}", "careers@{domain}", "info@{domain}",
    ])
    use_github_emails: bool = False
    use_hunter: bool = True
    use_apollo: bool = True
    hunter_api_key: str = ""
    apollo_api_key: str = ""
    github_pat: str = ""

    skip_careers_emails: bool = False
    min_confidence_threshold: float = 0.35
    prefer_personal_emails: bool = True

    scraper_filter_large_companies: bool = True
    scraper_max_employee_estimate: int = 500
    scraper_default_yc_batch: str = ""

    targeting_filter_large_companies: bool = True
    targeting_prefer_hiring_companies: bool = True
    targeting_preferred_stages: list[str] = field(default_factory=lambda: ["seed", "series_a", "series_b"])

    max_emails_per_day: int = 20
    min_delay_seconds: int = 60
    max_delay_seconds: int = 120

    subject_lines: list[str] = field(default_factory=lambda: [
        "Application - Full Stack Developer",
        "Full Stack Developer - React, Node.js, TypeScript",
        "Developer application",
        "Software Engineer application",
        "Frontend Engineer - React/Next.js - Application",
        "Interested in joining your engineering team",
    ])

    candidate_name: str = "Your Name"
    candidate_role: str = "Software developer"
    candidate_skills: list[str] = field(default_factory=lambda: ["Python", "JavaScript", "TypeScript"])
    candidate_projects: list[str] = field(default_factory=lambda: ["Example Project - Brief description (Tech Stack)"])
    candidate_achievements: list[str] = field(default_factory=list)
    candidate_certifications: list[str] = field(default_factory=list)
    candidate_internships: list[str] = field(default_factory=list)

    sender_name: str = ""
    github_url: str = ""
    portfolio_url: str = ""
    resume_url: str = ""
    linkedin_url: str = ""
    phone: str = ""
    resume_path: str = ""

    followup_days: int = 5
    followup_max: int = 2

    match_threshold: float = 0.0

    warmup_enabled: bool = False
    warmup_week1: int = 10
    warmup_week2: int = 20
    warmup_week3: int = 35
    warmup_sustained: int = 35

    tracking_base_url: str = ""
    target_locations: list[str] = field(default_factory=list)

    db_path: str = "outreach.db"

    log_level: str = "INFO"
    log_file: str = "outreach.log"

    def validate(self) -> None:
        """Sanity-check loaded config and warn on missing-but-recoverable fields."""
        assert isinstance(self.smtp_port, int), "smtp.port must be an integer"
        assert 1 <= self.smtp_port <= 65535, "smtp.port out of range"
        assert isinstance(self.max_emails_per_day, int), "sending.max_emails_per_day must be int"
        assert self.max_emails_per_day >= 1, "max_emails_per_day must be >= 1"
        assert 0.0 <= float(self.match_threshold) <= 1.0, "matching.threshold must be 0.0-1.0"
        assert 0.0 <= float(self.min_confidence_threshold) <= 1.0, "email_quality.min_confidence_threshold must be 0.0-1.0"
        supported = {"nvidia", "grok", "openrouter", "ollama"}
        if self.llm_provider not in supported:
            logger.warning("llm_provider '%s' is not supported; forcing nvidia", self.llm_provider)
            self.llm_provider = "nvidia"
        if self.llm_provider == "nvidia" and not self.nvidia_api_key:
            logger.warning("NVIDIA_API_KEY not set - will fall back through Grok/OpenRouter/Ollama at runtime")
        if self.llm_provider == "grok" and not self.grok_api_key:
            logger.warning("GROK_API_KEY not set - will fall back through OpenRouter/Ollama at runtime")
        if self.llm_provider == "openrouter" and not self.openrouter_api_key:
            logger.warning("OPENROUTER_API_KEY not set - falling back to ollama at runtime")
        if not self.smtp_email:
            logger.warning("SMTP_EMAIL not set - sending will fail")
        if not self.smtp_password:
            logger.warning("SMTP_PASSWORD not set - sending will fail")


def load_config() -> Config:
    """Load configuration from config.yaml, candidate_profile.yaml, and .env file."""
    project_root = Path(__file__).parent.parent.parent
    load_dotenv(project_root / ".env")

    config_path = Path(__file__).parent.parent / "config.yaml"
    yaml_data: dict[str, Any] = {}
    if config_path.exists():
        with open(config_path, "r", encoding="utf-8") as f:
            yaml_data = yaml.safe_load(f) or {}

    profile_path = project_root / "candidate_profile.yaml"
    profile_data: dict[str, Any] = {}
    if profile_path.exists():
        with open(profile_path, "r", encoding="utf-8") as f:
            profile_data = yaml.safe_load(f) or {}

    config = Config()

    config.llm_provider = yaml_data.get("llm_provider", config.llm_provider)

    nvidia = yaml_data.get("nvidia", {})
    config.nvidia_endpoint = nvidia.get("endpoint", config.nvidia_endpoint)
    config.nvidia_primary_model = nvidia.get("primary_model", config.nvidia_primary_model)
    config.nvidia_fallback_model = nvidia.get("fallback_model", config.nvidia_fallback_model)
    config.nvidia_timeout = nvidia.get("timeout", config.nvidia_timeout)

    grok = yaml_data.get("grok", {})
    config.grok_endpoint = grok.get("endpoint", config.grok_endpoint)
    config.grok_model = grok.get("model", config.grok_model)
    config.grok_timeout = grok.get("timeout", config.grok_timeout)

    openrouter = yaml_data.get("openrouter", {})
    config.openrouter_endpoint = openrouter.get("endpoint", config.openrouter_endpoint)
    config.openrouter_model = openrouter.get("model", config.openrouter_model)
    config.openrouter_timeout = openrouter.get("timeout", config.openrouter_timeout)

    ollama = yaml_data.get("ollama", {})
    config.ollama_endpoint = ollama.get("endpoint", config.ollama_endpoint)
    config.ollama_model = ollama.get("model", config.ollama_model)
    config.ollama_timeout = ollama.get("timeout", config.ollama_timeout)

    smtp = yaml_data.get("smtp", {})
    config.smtp_server = smtp.get("server", config.smtp_server)
    config.smtp_port = smtp.get("port", config.smtp_port)
    config.smtp_use_tls = smtp.get("use_tls", config.smtp_use_tls)

    imap = yaml_data.get("imap", {})
    config.imap_server = imap.get("server", config.imap_server)
    config.imap_port = imap.get("port", config.imap_port)
    config.imap_use_ssl = imap.get("use_ssl", config.imap_use_ssl)

    scraper = yaml_data.get("scraper", {})
    config.scraper_max_companies = scraper.get("max_companies", config.scraper_max_companies)
    config.scraper_min_delay = scraper.get("min_delay", config.scraper_min_delay)
    config.scraper_max_delay = scraper.get("max_delay", config.scraper_max_delay)
    config.scraper_user_agent = scraper.get("user_agent", config.scraper_user_agent)
    config.scraper_filter_large_companies = bool(scraper.get("filter_large_companies", config.scraper_filter_large_companies))
    config.scraper_max_employee_estimate = int(scraper.get("max_employee_estimate", config.scraper_max_employee_estimate))
    config.scraper_default_yc_batch = str(scraper.get("default_yc_batch", config.scraper_default_yc_batch))

    enrichment = yaml_data.get("enrichment", {})
    config.enrichment_timeout = enrichment.get("timeout", config.enrichment_timeout)
    config.enrichment_max_workers = enrichment.get("max_workers", config.enrichment_max_workers)
    config.enrichment_pages = enrichment.get("pages", config.enrichment_pages)

    email_finder = yaml_data.get("email_finder", {})
    config.email_finder_pages = email_finder.get("pages", config.email_finder_pages)
    config.email_finder_patterns = email_finder.get("patterns", config.email_finder_patterns)
    config.use_github_emails = bool(email_finder.get("use_github", config.use_github_emails))
    config.use_hunter = bool(email_finder.get("use_hunter", config.use_hunter))
    config.use_apollo = bool(email_finder.get("use_apollo", config.use_apollo))

    email_quality = yaml_data.get("email_quality", {})
    config.skip_careers_emails = bool(email_quality.get("skip_careers_emails", config.skip_careers_emails))
    config.min_confidence_threshold = float(email_quality.get("min_confidence_threshold", config.min_confidence_threshold))
    config.prefer_personal_emails = bool(email_quality.get("prefer_personal_emails", config.prefer_personal_emails))
    config.use_hunter = bool(email_quality.get("use_hunter", config.use_hunter))
    config.use_apollo = bool(email_quality.get("use_apollo", config.use_apollo))
    config.use_github_emails = bool(email_quality.get("use_github", config.use_github_emails))

    sending = yaml_data.get("sending", {})
    config.max_emails_per_day = sending.get("max_emails_per_day", config.max_emails_per_day)
    config.min_delay_seconds = sending.get("min_delay_seconds", config.min_delay_seconds)
    config.max_delay_seconds = sending.get("max_delay_seconds", config.max_delay_seconds)

    config.subject_lines = yaml_data.get("subject_lines", config.subject_lines)

    profile_candidate = profile_data.get("candidate", {})
    candidate = yaml_data.get("candidate", {})
    config.candidate_name = profile_candidate.get("name", candidate.get("name", config.candidate_name))
    config.candidate_role = profile_candidate.get("role", candidate.get("role", config.candidate_role))
    config.candidate_skills = profile_candidate.get("skills", candidate.get("skills", config.candidate_skills))
    config.candidate_projects = profile_candidate.get("projects", candidate.get("projects", config.candidate_projects))
    config.candidate_achievements = profile_candidate.get("achievements", config.candidate_achievements)
    config.candidate_certifications = profile_candidate.get("certifications", config.candidate_certifications)
    config.candidate_internships = profile_candidate.get("internships", config.candidate_internships)

    profile_subjects = profile_data.get("subject_lines")
    if profile_subjects:
        config.subject_lines = profile_subjects

    db = yaml_data.get("database", {})
    config.db_path = db.get("path", config.db_path)

    logging_cfg = yaml_data.get("logging", {})
    config.log_level = logging_cfg.get("level", config.log_level)
    config.log_file = logging_cfg.get("file", config.log_file)

    followup = yaml_data.get("followup", {})
    config.followup_days = followup.get("days", config.followup_days)
    config.followup_max = followup.get("max", config.followup_max)

    matching = yaml_data.get("matching", {})
    config.match_threshold = matching.get("threshold", config.match_threshold)

    warmup = yaml_data.get("warmup", {})
    config.warmup_enabled = warmup.get("enabled", config.warmup_enabled)
    config.warmup_week1 = warmup.get("week1", config.warmup_week1)
    config.warmup_week2 = warmup.get("week2", config.warmup_week2)
    config.warmup_week3 = warmup.get("week3", config.warmup_week3)
    config.warmup_sustained = warmup.get("sustained", max(config.warmup_week3, config.max_emails_per_day))

    targeting = yaml_data.get("targeting", {})
    config.targeting_filter_large_companies = bool(targeting.get("filter_large_companies", config.targeting_filter_large_companies))
    config.targeting_prefer_hiring_companies = bool(targeting.get("prefer_hiring_companies", config.targeting_prefer_hiring_companies))
    config.targeting_preferred_stages = list(targeting.get("preferred_stages", config.targeting_preferred_stages))

    config.target_locations = yaml_data.get("target_locations", config.target_locations)

    tracking = yaml_data.get("tracking", {})
    config.tracking_base_url = tracking.get("base_url", config.tracking_base_url)

    config.smtp_email = os.getenv("SMTP_EMAIL", "")
    config.smtp_password = os.getenv("SMTP_PASSWORD", "")
    config.imap_email = os.getenv("IMAP_EMAIL", "")
    config.imap_password = os.getenv("IMAP_PASSWORD", "")
    config.sender_name = os.getenv("SENDER_NAME", config.candidate_name)
    config.github_url = os.getenv("GITHUB_URL", "")
    config.portfolio_url = os.getenv("PORTFOLIO_URL", "")
    config.resume_url = os.getenv("RESUME_URL", "")
    config.linkedin_url = os.getenv("LINKEDIN_URL", "")
    config.phone = os.getenv("PHONE", "")
    config.resume_path = os.getenv("RESUME_PATH", "")
    config.tracking_base_url = os.getenv("TRACKING_BASE_URL", config.tracking_base_url)
    config.nvidia_api_key = os.getenv("NVIDIA_API_KEY", "")
    config.grok_api_key = os.getenv("GROK_API_KEY", "")
    config.openrouter_api_key = os.getenv("OPENROUTER_API_KEY", "")
    config.hunter_api_key = os.getenv("HUNTER_API_KEY", "")
    config.apollo_api_key = os.getenv("APOLLO_API_KEY", "")
    config.github_pat = os.getenv("GITHUB_PAT", "")

    env_provider = os.getenv("LLM_PROVIDER", "")
    if env_provider:
        config.llm_provider = env_provider

    config.validate()
    return config
