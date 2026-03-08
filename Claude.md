# AutoDev Outreach – Claude Development Guide

> **READ THIS FILE AT THE START OF EVERY SESSION.**
> This is the persistent context and rules file for this repository.
> Update this file after mistakes, lessons learned, or new best practices.

---

## PROJECT GOAL

Build a fully automated outreach system that:

1. Finds startup companies from YC directory
2. Enriches company data from their websites
3. Discovers contact emails
4. Generates personalized cold emails via local LLM (Ollama)
5. Sends outreach emails automatically via SMTP
6. Tracks outreach results in SQLite
7. Detects replies via IMAP

The system runs locally and operates daily.

---

## SYSTEM CONSTRAINTS (HARD RULES)

- **Language:** Python 3.11+
- **AI:** Ollama only (local LLM — no paid APIs)
- **Database:** SQLite (`outreach.db`)
- **Architecture:** Simple, flat modules — no over-engineering
- **Target machine:** Normal developer laptop
- **Secrets:** Environment variables via `.env` only — NEVER hardcode credentials

---

## PROJECT STRUCTURE

```
auto_outreach/
├── __init__.py
├── config.py              # Config loader (YAML + .env)
├── config.yaml            # Default configuration values
├── outreach.py            # CLI entry point (argparse)
│
├── scraper/
│   ├── __init__.py
│   └── yc_scraper.py      # YC company scraper
│
├── enrichment/
│   ├── __init__.py
│   └── website_parser.py  # Website data enrichment
│
├── email_finder/
│   ├── __init__.py
│   └── finder.py          # Email discovery
│
├── ai/
│   ├── __init__.py
│   └── generator.py       # LLM email generator (Ollama)
│
├── sender/
│   ├── __init__.py
│   └── smtp_sender.py     # SMTP email sender
│
├── tracker/
│   ├── __init__.py
│   ├── database.py        # SQLite CRUD operations
│   └── schema.sql         # Database schema
│
├── reply_monitor/
│   ├── __init__.py
│   └── imap_reader.py     # IMAP reply monitor
│
├── tests/
│   ├── test_database.py
│   ├── test_scraper.py
│   ├── test_enrichment.py
│   ├── test_email_finder.py
│   ├── test_generator.py
│   ├── test_sender.py
│   ├── test_reply_monitor.py
│   ├── test_cli.py
│   └── test_integration.py
│
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

---

## DATABASE SCHEMA

**Database:** `outreach.db`

### Table: `companies`

| Column | Type | Notes |
|--------|------|-------|
| id | INTEGER PK | Auto-increment |
| name | TEXT NOT NULL | |
| website | TEXT UNIQUE NOT NULL | Dedupe key |
| description | TEXT | |
| industry | TEXT | |
| mission | TEXT | From enrichment |
| product_description | TEXT | From enrichment |
| keywords | TEXT | From enrichment |
| scraped_at | DATETIME | Default CURRENT_TIMESTAMP |

### Table: `contacts`

| Column | Type | Notes |
|--------|------|-------|
| id | INTEGER PK | Auto-increment |
| company_id | INTEGER FK | References companies(id) |
| email | TEXT UNIQUE NOT NULL | Dedupe key |
| role | TEXT | |
| confidence_score | REAL | 0.0–1.0 |
| source | TEXT | 'scraped', 'pattern', 'fallback' |

### Table: `outreach_emails`

| Column | Type | Notes |
|--------|------|-------|
| id | INTEGER PK | Auto-increment |
| contact_id | INTEGER FK | References contacts(id) |
| subject | TEXT NOT NULL | |
| body | TEXT NOT NULL | |
| status | TEXT | Default 'pending' |
| created_at | DATETIME | Default CURRENT_TIMESTAMP |
| sent_at | DATETIME | Set when sent |

### Status Flow

`pending` → `sent` → `replied` → `interview` / `rejected`

---

## MODULES

### 1. Company Scraper (`scraper/yc_scraper.py`)
- Source: YC directory (prefer Algolia API over HTML scraping)
- Extract: name, website, description, industry
- Deduplicate by website URL
- Rate limit: 2–5s delay between requests

### 2. Website Enrichment (`enrichment/website_parser.py`)
- Scrape: `/`, `/about`, `/product`, `/careers`
- Extract: mission, product description, tech keywords
- Timeout: 10s per request
- Skip unreachable sites gracefully

### 3. Email Finder (`email_finder/finder.py`)
- Strategy 1: Scrape `/contact`, `/about`, `/team` for emails
- Strategy 2: Pattern generation (`founder@`, `hello@`, `contact@`, `jobs@`)
- Strategy 3: Fallback (`careers@domain.com`)
- Confidence scoring: scraped=0.9, contact@=0.7, founder@=0.5, fallback=0.3

### 4. AI Email Generator (`ai/generator.py`)
- API: `http://localhost:11434/api/generate`
- Models: `llama3`, `mistral`, `deepseek-coder`
- Email must be <120 words, mention company product
- Rotate subject lines from config
- Auto-append signature (name, GitHub, Portfolio, Resume)

### 5. SMTP Sender (`sender/smtp_sender.py`)
- Server: `smtp.gmail.com:587` with TLS
- Auth: Gmail app password from env var
- Max 20 emails/day (configurable)
- Random delay: 60–120s between sends
- Support `--dry-run` mode

### 6. Reply Monitor (`reply_monitor/imap_reader.py`)
- IMAP: `imap.gmail.com:993` with SSL
- Match sender against contacts table
- Update status: `sent` → `replied`

### 7. CLI (`outreach.py`)
- Subcommands: `scrape`, `enrich`, `find-emails`, `generate`, `send`, `track`, `stats`, `run`
- `run` = full pipeline in order
- Logging to console + `outreach.log`

---

## ANTI-SPAM RULES

- Max 20 emails/day (new account)
- Random 60–120s delay between each send
- Every email body must be unique (LLM-generated)
- Rotate subject lines
- Warm up email account before going to 50/day

---

## SUBJECT LINE ROTATION

1. Frontend developer interested in contributing
2. Developer interested in your startup
3. React developer interested in helping build
4. Full stack developer interested in your product

---

## EMAIL TEMPLATE (Signature Block)

```
Best,
{SENDER_NAME}

GitHub: [link]
Portfolio: [link]
Resume: [link]
```

---

## DEVELOPMENT ORDER

Build modules in this exact order:

1. **Phase 0:** Project scaffolding, config, dependencies
2. **Phase 1:** Database & tracker
3. **Phase 2:** Company scraper
4. **Phase 3:** Website enrichment
5. **Phase 4:** Email finder
6. **Phase 5:** AI email generator
7. **Phase 6:** SMTP sender
8. **Phase 7:** Reply monitor
9. **Phase 8:** CLI interface & pipeline
10. **Phase 9:** Testing & polish

> See `BUILD_PLAN.md` for the full detailed phase-wise plan.

---

## DEVELOPMENT RULES FOR CLAUDE

### Code Quality
- Keep functions small and single-purpose
- Use type hints on function signatures
- Use Python `logging` module (not `print()`) for all output
- Handle errors at module boundaries — don't silently swallow exceptions
- Use `pathlib.Path` for file paths

### Security
- NEVER hardcode passwords, API keys, or email credentials
- Load all secrets from environment variables via `python-dotenv`
- Add `.env` to `.gitignore`
- Use TLS for all SMTP and IMAP connections
- Validate/sanitize any data before inserting into SQL (use parameterized queries)

### Database
- Always use parameterized queries (`?` placeholders) — NEVER string format SQL
- Use `INSERT OR IGNORE` for deduplication
- Close connections properly (use context managers)

### Testing
- Write tests for each module as you build it
- Use `unittest.mock` for external dependencies (HTTP, SMTP, IMAP, Ollama)
- Tests should run without network access

### Workflow
- Build one phase at a time, test it, then move to the next
- If a mistake is made, document the lesson in this file under LESSONS LEARNED
- Always read this file at the start of each session

---

## LESSONS LEARNED

_This section will be updated as the project progresses. Record mistakes, gotchas, and solutions here._

- **Windows file locking (SQLite):** On Windows, `os.unlink()` on a `.db` file fails with `PermissionError: [WinError 32]` if the SQLite connection is still open. Always call `db.close()` before deleting temp database files in tests.
- **PowerShell quoting:** `python.exe -c "..."` doesn't work reliably in PowerShell. Use the call operator: `& "path/to/python.exe" -c "..."`.
- **Terminal timeouts:** Large downloads (e.g., Ollama 1.17GB) get cancelled when run in foreground terminals with timeouts. Use background terminal for long downloads.
- **Model selection (8GB RAM, CPU-only):** phi3 (Phi-3 Mini, 3.8B params, ~2.3GB) is the best fit. Larger models (llama3 8B, mistral 7B) will be too slow or cause OOM on 8GB RAM without a dedicated GPU.
- **Ollama timeout:** llama3 on CPU takes ~90-120s per generation. First request after cold start can exceed 120s. Set timeout to 300s to be safe.
- **LLM meta-commentary:** llama3 tends to append "(Note: I've kept it under 100 words...)" or "(No signature)" after the email body. Must strip these in `_clean_output()` with regex.
- **LLM hallucination in emails:** Without explicit "do NOT invent features" and "do NOT claim skills I don't have" instructions, llama3 will fabricate company features and candidate skills. Always be very explicit about what info to use.
- **YC founder detection:** The "Active Founders" section on YC company pages uses a pipe-delimited format: `Name|Role|Bio`. Parsing this structured pattern is far more reliable than generic tag-based scraping which matches navbars and city names.
- **Sign-off regex edge case:** The sign-off removal regex `\n\s*(Best...)\s*\n.*$` fails when the sign-off is the last line (no trailing \n). Fix: `(\s*\n.*)?$` to make trailing content optional.

---

## CLI QUICK REFERENCE

```bash
python outreach.py scrape          # Scrape YC companies
python outreach.py enrich          # Enrich company data
python outreach.py find-emails     # Discover contact emails
python outreach.py generate        # Generate emails via LLM
python outreach.py send            # Send pending emails
python outreach.py send --dry-run  # Preview without sending
python outreach.py track           # Check for replies
python outreach.py stats           # Show statistics
python outreach.py run             # Full pipeline
```