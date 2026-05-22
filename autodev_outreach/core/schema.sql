CREATE TABLE IF NOT EXISTS companies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    website TEXT UNIQUE NOT NULL,
    description TEXT,
    industry TEXT,
    mission TEXT,
    product_description TEXT,
    keywords TEXT,
    founder_name TEXT DEFAULT '',
    is_hiring INTEGER DEFAULT 0,
    location TEXT DEFAULT '',
    yc_slug TEXT DEFAULT '',
    scraped_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL,
    email TEXT UNIQUE NOT NULL,
    role TEXT,
    confidence_score REAL DEFAULT 0.5,
    source TEXT,
    match_score REAL DEFAULT 0.0,
    FOREIGN KEY (company_id) REFERENCES companies(id)
);

CREATE TABLE IF NOT EXISTS outreach_emails (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    contact_id INTEGER NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    status TEXT DEFAULT 'pending',
    send_attempts INTEGER DEFAULT 0,
    reply_snippet TEXT DEFAULT '',
    is_followup INTEGER DEFAULT 0,
    followup_number INTEGER DEFAULT 0,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    sent_at DATETIME,
    opened_at DATETIME,
    open_count INTEGER DEFAULT 0,
    click_count INTEGER DEFAULT 0,
    tracking_id TEXT UNIQUE,
    FOREIGN KEY (contact_id) REFERENCES contacts(id)
);

-- Successful email patterns used for prompt fine-tuning
CREATE TABLE IF NOT EXISTS successful_patterns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email_id INTEGER NOT NULL,
    company_name TEXT NOT NULL,
    industry TEXT,
    body_snippet TEXT NOT NULL,
    subject TEXT,
    word_count INTEGER,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (email_id) REFERENCES outreach_emails(id)
);

-- Link click tracking
CREATE TABLE IF NOT EXISTS link_clicks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email_id INTEGER NOT NULL,
    tracking_id TEXT NOT NULL,
    link_name TEXT,
    original_url TEXT NOT NULL,
    clicked_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (email_id) REFERENCES outreach_emails(id)
);

-- Company enrichment cache for RAG
CREATE TABLE IF NOT EXISTS company_embeddings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL UNIQUE,
    full_text TEXT NOT NULL,
    keywords_expanded TEXT,
    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (company_id) REFERENCES companies(id)
);
