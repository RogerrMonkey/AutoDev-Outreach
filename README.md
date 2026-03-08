# AutoDev Outreach

**Fully automated cold outreach system for developers seeking startup opportunities.**

Discovers companies, enriches data from their websites, finds contact emails, generates personalized cold emails using AI, sends them via SMTP, and tracks replies — all running locally.

---

## Features

- **Multi-source company discovery** — Scrapes Y Combinator directory (via Algolia API) and Indian startup ecosystem
- **Website enrichment** — Extracts product descriptions, tech stacks, founder names, and hiring signals from company websites
- **3-tier email discovery** — Scrapes contact pages, generates pattern-based emails, and falls back to common addresses with confidence scoring
- **AI-powered email generation** — Uses GitHub Models API (GPT-4o-mini) or local Ollama (llama3, mistral, etc.) to generate unique, personalized emails
- **Email quality guardrails** — 50+ banned phrase detection, few-shot examples, humanization pass, retry logic on validation failure
- **Anti-spam protections** — Daily send limits, random delays, subject line rotation, email warmup progression
- **Follow-up automation** — Generates and sends follow-up emails after configurable waiting periods
- **Reply tracking** — Monitors inbox via IMAP and updates contact status automatically
- **Streamlit dashboard** — Real-time metrics, pipeline funnel, historical charts, and segment filtering
- **Fully configurable** — YAML config + environment variables, no hardcoded values
- **Resume attachment support** — Attach PDF resume to outgoing emails

---

## Architecture

```
Company Sources ──► Scraper ──► Database ──► Enrichment ──► Email Finder
                                                                │
                                                                ▼
Reply Monitor ◄── SMTP Sender ◄── AI Email Generator ◄── Contact + Company Data
```

All data stored locally in SQLite. AI generation via GitHub Models API or local Ollama. No third-party email platforms.

---

## Requirements

- Python 3.11+
- Gmail account with [App Password](https://support.google.com/accounts/answer/185833)
- **One of:**
  - [GitHub Personal Access Token](https://github.com/settings/tokens) with Models access (recommended)
  - [Ollama](https://ollama.ai) installed and running locally

---

## Quick Start

```bash
# 1. Clone the repository
git clone https://github.com/YOUR_USERNAME/autodev-outreach.git
cd autodev-outreach

# 2. Create virtual environment
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # macOS/Linux

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure environment
cp .env.example .env          # macOS/Linux
copy .env.example .env        # Windows
# Edit .env with your credentials and profile info

# 5. Customize your profile
# Edit auto_outreach/config.yaml — set your name, skills, projects, and subject lines

# 6. Preview the full pipeline (no emails sent)
python -m auto_outreach.outreach run --dry-run

# 7. Run for real
python -m auto_outreach.outreach run
```

---

## Configuration

### Environment Variables (`.env`)

| Variable | Description |
|----------|-------------|
| `SMTP_EMAIL` | Gmail address for sending |
| `SMTP_PASSWORD` | Gmail app password |
| `IMAP_EMAIL` | Gmail address for reply tracking |
| `IMAP_PASSWORD` | Gmail app password |
| `LLM_PROVIDER` | `github` (recommended) or `ollama` |
| `GITHUB_MODELS_TOKEN` | GitHub PAT with Models access |
| `SENDER_NAME` | Your name (used in email signature) |
| `GITHUB_URL` | Your GitHub profile link |
| `PORTFOLIO_URL` | Your portfolio website |
| `RESUME_URL` | Link to your online resume |
| `LINKEDIN_URL` | Your LinkedIn profile |
| `PHONE` | Your phone number (optional) |
| `RESUME_PATH` | Path to resume PDF for attachment |

### Settings (`auto_outreach/config.yaml`)

Customize: LLM model, daily send limits, delays, subject lines, candidate profile (name, role, skills, projects), scraper settings, and more.

---

## CLI Commands

```bash
python -m auto_outreach.outreach scrape          # Scrape YC companies
python -m auto_outreach.outreach scrape-india    # Scrape Indian tech companies
python -m auto_outreach.outreach enrich          # Enrich company data from websites
python -m auto_outreach.outreach find-emails     # Discover contact emails
python -m auto_outreach.outreach generate        # Generate personalized emails via LLM
python -m auto_outreach.outreach send            # Send pending emails
python -m auto_outreach.outreach send --dry-run  # Preview without sending
python -m auto_outreach.outreach track           # Check for replies via IMAP
python -m auto_outreach.outreach followup        # Generate & send follow-up emails
python -m auto_outreach.outreach stats           # Show outreach statistics
python -m auto_outreach.outreach dashboard       # Launch Streamlit dashboard
python -m auto_outreach.outreach run             # Full pipeline
python -m auto_outreach.outreach run --dry-run   # Full pipeline (preview only)
```

---

## Project Structure

```
auto_outreach/
├── config.py              # Config loader (YAML + .env)
├── config.yaml            # Default configuration values
├── outreach.py            # CLI entry point (argparse)
├── dashboard.py           # Streamlit analytics dashboard
├── scraper/
│   ├── yc_scraper.py      # Y Combinator company scraper
│   └── india_scraper.py   # Indian startup scraper
├── enrichment/
│   └── website_parser.py  # Website data enrichment
├── email_finder/
│   └── finder.py          # Email discovery (scrape + patterns)
├── ai/
│   └── generator.py       # LLM email generator (GitHub Models / Ollama)
├── sender/
│   └── smtp_sender.py     # SMTP email sender with anti-spam
├── tracker/
│   ├── database.py        # SQLite CRUD operations
│   └── schema.sql         # Database schema
├── reply_monitor/
│   └── imap_reader.py     # IMAP reply monitor
└── tests/
    └── *.py               # Unit & integration tests
```

---

## Anti-Spam Safety

- Max 20 emails/day (configurable, with warmup progression)
- Random 60–120 second delay between sends
- Every email body is uniquely LLM-generated
- Subject lines rotate automatically
- Banned phrase detection prevents generic/robotic emails
- `--dry-run` mode for safe testing

---

## Running Tests

```bash
python -m pytest tests/ -v
```

All tests mock external dependencies (HTTP, SMTP, IMAP, LLM) and run without network access.

---

## Dashboard

Launch the Streamlit analytics dashboard:

```bash
python -m auto_outreach.outreach dashboard
```

Displays key metrics, email status breakdown, pipeline funnel, response rates, and historical trends.

---

## Roadmap

See [improvements](#suggested-improvements) below for planned enhancements.

### Suggested Improvements

**Email Quality & Deliverability**
- Integrate email verification APIs (ZeroBounce, Hunter.io) to validate addresses before sending
- Add SPF/DKIM/DMARC validation checks
- Implement bounce tracking and auto-removal of invalid addresses
- A/B test subject lines and email templates with conversion tracking
- Add sentiment analysis on generated emails before sending

**AI & Personalization**
- Fine-tune models on successful outreach emails that got replies
- Implement RAG (Retrieval-Augmented Generation) with company data for deeper personalization
- Multi-turn conversation support for reply handling
- Dynamic tone adjustment based on company culture analysis
- Use embeddings to match candidate skills to company tech stack more intelligently

**Data Pipeline**
- Add more company sources (LinkedIn Jobs API, Glassdoor, Crunchbase, AngelList)
- Implement incremental scraping (only fetch new/updated companies)
- Add data validation and cleaning pipeline
- Company deduplication using fuzzy matching
- Scrape job postings to target companies actively hiring for relevant roles

**Infrastructure & Reliability**
- Add retry queues with exponential backoff for failed sends
- Implement proper task scheduling (APScheduler or Celery)
- Add health checks and monitoring alerts
- Containerize with Docker for consistent deployment
- Add CI/CD pipeline with automated testing

**Security & Compliance**
- Add unsubscribe link generation and tracking
- CAN-SPAM / GDPR compliance features
- Rate limiting per domain (not just daily totals)
- Email content scanning for compliance before sending

**Analytics & Intelligence**
- Track open rates (via tracking pixel)
- Click-through rate tracking for portfolio/resume links
- Response time analytics
- Best time-to-send optimization
- Company engagement scoring

---

## License

MIT
