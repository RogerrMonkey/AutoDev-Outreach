import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv


@dataclass
class Config:
    """Central configuration loaded from config.yaml + .env"""

    # LLM provider: "github" or "ollama"
    llm_provider: str = "github"

    # Ollama
    ollama_endpoint: str = "http://localhost:11434/api/generate"
    ollama_model: str = "llama3"
    ollama_timeout: int = 120

    # GitHub Models API
    github_models_endpoint: str = "https://models.github.ai/inference/chat/completions"
    github_models_model: str = "gpt-4o-mini"
    github_models_token: str = ""
    github_models_timeout: int = 60

    # SMTP
    smtp_server: str = "smtp.gmail.com"
    smtp_port: int = 587
    smtp_use_tls: bool = True
    smtp_email: str = ""
    smtp_password: str = ""

    # IMAP
    imap_server: str = "imap.gmail.com"
    imap_port: int = 993
    imap_use_ssl: bool = True
    imap_email: str = ""
    imap_password: str = ""

    # Scraper
    scraper_max_companies: int = 50
    scraper_min_delay: int = 2
    scraper_max_delay: int = 5
    scraper_user_agent: str = "Mozilla/5.0 (compatible; AutoDevOutreach/1.0)"

    # Enrichment
    enrichment_timeout: int = 10
    enrichment_pages: list[str] = field(default_factory=lambda: ["/", "/about", "/product", "/careers"])

    # Email finder
    email_finder_pages: list[str] = field(default_factory=lambda: ["/contact", "/about", "/team"])
    email_finder_patterns: list[str] = field(default_factory=lambda: [
        "founder@{domain}", "hello@{domain}", "contact@{domain}",
        "jobs@{domain}", "careers@{domain}", "info@{domain}",
    ])

    # Sending
    max_emails_per_day: int = 20
    min_delay_seconds: int = 60
    max_delay_seconds: int = 120

    # Subject lines
    subject_lines: list[str] = field(default_factory=lambda: [
        "Application — Full Stack Developer",
        "Full Stack Developer — React, Node.js, TypeScript",
        "Developer application",
        "Software Engineer application",
        "Frontend Engineer — React/Next.js — Application",
        "Interested in joining your engineering team",
    ])

    # Candidate profile (loaded from candidate_profile.yaml if present)
    candidate_name: str = "Your Name"
    candidate_role: str = "Software developer"
    candidate_skills: list[str] = field(default_factory=lambda: [
        "Python", "JavaScript", "TypeScript",
    ])
    candidate_projects: list[str] = field(default_factory=lambda: [
        "Example Project — Brief description (Tech Stack)",
    ])
    candidate_achievements: list[str] = field(default_factory=list)
    candidate_certifications: list[str] = field(default_factory=list)
    candidate_internships: list[str] = field(default_factory=list)

    # Sender identity (from .env)
    sender_name: str = ""
    github_url: str = ""
    portfolio_url: str = ""
    resume_url: str = ""
    linkedin_url: str = ""
    phone: str = ""
    resume_path: str = ""  # Local path to resume PDF for attachment

    # Follow-up settings
    followup_days: int = 5  # Days after send before follow-up
    followup_max: int = 2   # Max follow-ups per contact

    # Match scoring
    match_threshold: float = 0.0  # Minimum match_score to generate email (0 = disabled)

    # Email warmup
    warmup_enabled: bool = False
    warmup_week1: int = 10
    warmup_week2: int = 20
    warmup_week3: int = 35

    # Tracking
    tracking_base_url: str = ""  # e.g. "http://your-server:8321" — empty = tracking disabled

    # Location filtering
    target_locations: list[str] = field(default_factory=list)  # e.g. ["India", "Remote"]

    # Database
    db_path: str = "outreach.db"

    # Logging
    log_level: str = "INFO"
    log_file: str = "outreach.log"


def load_config() -> Config:
    """Load configuration from config.yaml, candidate_profile.yaml, and .env file."""
    # Load .env
    project_root = Path(__file__).parent.parent
    load_dotenv(project_root / ".env")

    # Load YAML
    config_path = Path(__file__).parent / "config.yaml"
    yaml_data: dict[str, Any] = {}
    if config_path.exists():
        with open(config_path, "r", encoding="utf-8") as f:
            yaml_data = yaml.safe_load(f) or {}

    # Load candidate profile (personal data, gitignored)
    profile_path = project_root / "candidate_profile.yaml"
    profile_data: dict[str, Any] = {}
    if profile_path.exists():
        with open(profile_path, "r", encoding="utf-8") as f:
            profile_data = yaml.safe_load(f) or {}

    config = Config()

    # Map YAML values
    config.llm_provider = yaml_data.get("llm_provider", config.llm_provider)

    ollama = yaml_data.get("ollama", {})
    config.ollama_endpoint = ollama.get("endpoint", config.ollama_endpoint)
    config.ollama_model = ollama.get("model", config.ollama_model)
    config.ollama_timeout = ollama.get("timeout", config.ollama_timeout)

    github_models = yaml_data.get("github_models", {})
    config.github_models_endpoint = github_models.get("endpoint", config.github_models_endpoint)
    config.github_models_model = github_models.get("model", config.github_models_model)
    config.github_models_timeout = github_models.get("timeout", config.github_models_timeout)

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

    enrichment = yaml_data.get("enrichment", {})
    config.enrichment_timeout = enrichment.get("timeout", config.enrichment_timeout)
    config.enrichment_pages = enrichment.get("pages", config.enrichment_pages)

    email_finder = yaml_data.get("email_finder", {})
    config.email_finder_pages = email_finder.get("pages", config.email_finder_pages)
    config.email_finder_patterns = email_finder.get("patterns", config.email_finder_patterns)

    sending = yaml_data.get("sending", {})
    config.max_emails_per_day = sending.get("max_emails_per_day", config.max_emails_per_day)
    config.min_delay_seconds = sending.get("min_delay_seconds", config.min_delay_seconds)
    config.max_delay_seconds = sending.get("max_delay_seconds", config.max_delay_seconds)

    config.subject_lines = yaml_data.get("subject_lines", config.subject_lines)

    # Candidate profile: candidate_profile.yaml takes priority over config.yaml
    profile_candidate = profile_data.get("candidate", {})
    candidate = yaml_data.get("candidate", {})
    config.candidate_name = profile_candidate.get("name", candidate.get("name", config.candidate_name))
    config.candidate_role = profile_candidate.get("role", candidate.get("role", config.candidate_role))
    config.candidate_skills = profile_candidate.get("skills", candidate.get("skills", config.candidate_skills))
    config.candidate_projects = profile_candidate.get("projects", candidate.get("projects", config.candidate_projects))
    config.candidate_achievements = profile_candidate.get("achievements", config.candidate_achievements)
    config.candidate_certifications = profile_candidate.get("certifications", config.candidate_certifications)
    config.candidate_internships = profile_candidate.get("internships", config.candidate_internships)

    # Subject lines: profile takes priority
    profile_subjects = profile_data.get("subject_lines")
    if profile_subjects:
        config.subject_lines = profile_subjects

    db = yaml_data.get("database", {})
    config.db_path = db.get("path", config.db_path)

    logging_cfg = yaml_data.get("logging", {})
    config.log_level = logging_cfg.get("level", config.log_level)
    config.log_file = logging_cfg.get("file", config.log_file)

    # Follow-up settings
    followup = yaml_data.get("followup", {})
    config.followup_days = followup.get("days", config.followup_days)
    config.followup_max = followup.get("max", config.followup_max)

    # Match scoring
    matching = yaml_data.get("matching", {})
    config.match_threshold = matching.get("threshold", config.match_threshold)

    # Email warmup
    warmup = yaml_data.get("warmup", {})
    config.warmup_enabled = warmup.get("enabled", config.warmup_enabled)
    config.warmup_week1 = warmup.get("week1", config.warmup_week1)
    config.warmup_week2 = warmup.get("week2", config.warmup_week2)
    config.warmup_week3 = warmup.get("week3", config.warmup_week3)

    # Location filtering
    config.target_locations = yaml_data.get("target_locations", config.target_locations)

    # Tracking
    tracking = yaml_data.get("tracking", {})
    config.tracking_base_url = tracking.get("base_url", config.tracking_base_url)

    # Load secrets from environment variables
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
    config.github_models_token = os.getenv("GITHUB_MODELS_TOKEN", "")
    config.tracking_base_url = os.getenv("TRACKING_BASE_URL", config.tracking_base_url)

    # Allow .env to override provider
    env_provider = os.getenv("LLM_PROVIDER", "")
    if env_provider:
        config.llm_provider = env_provider

    return config
