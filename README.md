# AutoDev Outreach

Automated, local-first developer outreach pipeline. It scrapes startup company sources, enriches company data, finds emails, generates personalized outreach with an LLM fallback chain, sends via Gmail SMTP, and tracks replies via IMAP. Everything runs on a laptop with SQLite storage.

## What it does

- Collects companies from multiple sources (YC, India, Crunchbase, LinkedIn, GitHub Trending)
- Enriches company profiles by scraping websites
- Discovers contact emails via APIs and site parsing, with pattern-based fallbacks
- Generates outreach emails with provider fallback (NVIDIA NIM, Grok, OpenRouter, Ollama)
- Sends emails with rate limits and randomized delays
- Tracks replies and updates statuses
- Provides a Streamlit dashboard and export commands

## Architecture at a glance

Pipeline stages:

1. Scrape sources -> companies
2. Enrich websites -> product + keywords
3. Find emails -> contacts
4. Generate emails -> outreach_emails
5. Send -> SMTP
6. Track replies -> IMAP

State is stored in `outreach.db` and all stages are independently runnable.

## Requirements

- Python 3.11+
- Optional: Ollama running locally for the final LLM fallback
- Gmail account with App Passwords enabled for SMTP/IMAP

## Quick start

```bash
# 1) Create venv and install deps
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# 2) Configure secrets and profile
copy .env.example .env
copy candidate_profile.example.yaml candidate_profile.yaml

# 3) Run a dry pipeline
python -m autodev_outreach.cli run --dry-run
```

## Configuration

- `autodev_outreach/config.yaml` holds defaults for providers, scraping, sending limits, and tracking.
- `.env` holds secrets (API keys, Gmail credentials).
- `candidate_profile.yaml` is used by the generator to personalize email content.

Common `.env` variables:

```
SMTP_EMAIL=your_email@gmail.com
SMTP_PASSWORD=your_gmail_app_password
IMAP_EMAIL=your_email@gmail.com
IMAP_PASSWORD=your_gmail_app_password
NVIDIA_API_KEY=...
GROK_API_KEY=...
OPENROUTER_API_KEY=...
HUNTER_API_KEY=...
APOLLO_API_KEY=...
GITHUB_PAT=...
SENDER_NAME=Your Name
GITHUB_URL=https://github.com/yourprofile
PORTFOLIO_URL=https://yourportfolio.com
RESUME_URL=https://yourresume.com
LINKEDIN_URL=https://linkedin.com/in/yourprofile
```

## CLI commands

All commands are available via `python -m autodev_outreach.cli <command>`.

Core pipeline:

```
# Scrape sources
scrape
scrape-india
scrape-crunchbase
scrape-linkedin
scrape-github-trending

# Enrich and find contacts
enrich
find-emails
find-founder-emails --company "Acme" --save

# Generate and send
generate
send --dry-run
track
follow-up --dry-run

# Run full pipeline
run --dry-run
```

Operations:

```
# Dashboard
python -m autodev_outreach.cli dashboard

# Tracking server
python -m autodev_outreach.cli tracking-server --port 8321

# Stats and exports
python -m autodev_outreach.cli stats
python -m autodev_outreach.cli export --format csv

# Reset data (requires confirmation)
python -m autodev_outreach.cli reset --stage emails --confirm
```

## Data and outputs

- `outreach.db` stores companies, contacts, and outreach emails
- `outreach.log` captures run logs
- `outreach_export_*.csv` / `outreach_export_*.json` are export outputs

All of the above are gitignored by default.

## Project layout

```
autodev_outreach/
  cli.py
  config.yaml
  dashboard.py
  tracking_server.py
  core/
  pipeline/
  scrapers/
  tests/
```

## Tests

```bash
python -m pytest autodev_outreach/tests/ -v --tb=short
```

## Safety and privacy

- Never commit `.env` or `candidate_profile.yaml`
- Do not commit `outreach.db` or logs
- Use Gmail App Passwords instead of your main account password

## License

MIT license
