"""Streamlit dashboard for AutoDev Outreach."""

import csv
import io
import socket
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import requests
import streamlit as st

from autodev_outreach.core.config import Config, load_config
from autodev_outreach.core.database import OutreachDB

DB_PATH = Path(__file__).parent.parent / "outreach.db"
PROJECT_ROOT = Path(__file__).parent.parent


def get_connection() -> sqlite3.Connection:
    """Open a sqlite3 connection with Row factory for the dashboard's read queries."""
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def fetch_rows(conn: sqlite3.Connection, sql: str) -> list[dict]:
    """Run a parameterless SELECT and materialise the result as a list of dicts."""
    return [dict(r) for r in conn.execute(sql).fetchall()]


def llm_health_status(config: Config) -> tuple[str, bool]:
    """Probe the configured LLM provider's models endpoint.

    Returns (provider_label, ok).
    """
    provider = (config.llm_provider or "").strip().lower()

    def _ok(url: str, headers: dict | None = None) -> bool:
        try:
            r = requests.get(url, headers=headers or {}, timeout=3)
            return r.status_code == 200
        except requests.RequestException:
            return False

    if provider == "nvidia":
        if not config.nvidia_api_key:
            return ("NVIDIA NIM (no key)", False)
        url = config.nvidia_endpoint.rstrip("/") + "/models"
        return ("NVIDIA NIM", _ok(url, {"Authorization": f"Bearer {config.nvidia_api_key}"}))

    if provider == "grok":
        if not config.grok_api_key:
            return ("Grok (no key)", False)
        url = config.grok_endpoint.rstrip("/") + "/models"
        return ("Grok / xAI", _ok(url, {"Authorization": f"Bearer {config.grok_api_key}"}))

    if provider == "openrouter":
        if not config.openrouter_api_key:
            return ("OpenRouter (no key)", False)
        return (
            "OpenRouter",
            _ok("https://openrouter.ai/api/v1/models", {"Authorization": f"Bearer {config.openrouter_api_key}"}),
        )

    if provider == "ollama":
        return ("Ollama (local)", _ok("http://localhost:11434/api/tags"))

    return (f"Unknown ({provider})", False)


def smtp_health() -> bool:
    """TCP-probe Gmail SMTP to render a green/red badge in the dashboard header."""
    try:
        with socket.create_connection(("smtp.gmail.com", 587), timeout=3):
            return True
    except OSError:
        return False


def to_csv_string(rows: list[dict]) -> str:
    """Serialise a list of dicts to a CSV string for the Export tab download button."""
    output = io.StringIO()
    fieldnames = list(rows[0].keys()) if rows else [
        "email_id", "status", "send_attempts", "subject", "body", "created_at", "sent_at",
        "contact_email", "role", "source", "company_name", "company_website",
    ]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def run_pipeline_step(args: list[str], output_box) -> None:
    """Run a CLI subcommand and stream stdout into the given Streamlit text-area placeholder."""
    cmd = [sys.executable, "-m", "autodev_outreach.cli"] + args
    output_box.text(f"$ {' '.join(cmd)}\n")
    buffer = [f"$ {' '.join(cmd)}"]

    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(PROJECT_ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
    except FileNotFoundError as exc:
        output_box.text(f"Failed to launch: {exc}")
        return

    assert proc.stdout is not None
    for line in proc.stdout:
        buffer.append(line.rstrip())
        # Keep last ~200 lines visible to bound the text-area height
        output_box.text("\n".join(buffer[-200:]))
    proc.wait()
    buffer.append(f"\n[exit {proc.returncode}]")
    output_box.text("\n".join(buffer[-200:]))
    st.session_state.setdefault("last_run", {})[" ".join(args)] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def main() -> None:
    """Streamlit entry point â€” renders Overview / Reply Inbox / Export / Pipeline Control tabs."""
    st.set_page_config(page_title="AutoDev Outreach", page_icon="Email", layout="wide")
    st.title("AutoDev Outreach Dashboard")

    if not DB_PATH.exists():
        st.warning("Database not found. Run the pipeline first (python -m autodev_outreach.cli run).")
        return

    config = load_config()
    db = OutreachDB(str(DB_PATH))
    conn = get_connection()

    provider_label, llm_ok = llm_health_status(config)
    smtp_ok = smtp_health()
    stats = db.get_stats()
    sent_today = stats.get("sent_today", 0)
    daily_limit = config.max_emails_per_day

    h1, h2, h3 = st.columns(3)
    h1.markdown(f"{provider_label}: {'GREEN' if llm_ok else 'RED'}")
    h2.markdown(f"Gmail SMTP: {'GREEN' if smtp_ok else 'RED'}")
    ratio = min(1.0, sent_today / max(1, daily_limit))
    h3.progress(ratio, text=f"{sent_today} / {daily_limit} sent today")

    tabs = st.tabs(["Overview", "Reply Inbox", "Export", "Pipeline Control"])

    # â”€â”€ Overview â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    with tabs[0]:
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Companies", stats.get("companies", 0))
        c2.metric("Contacts", stats.get("contacts", 0))
        c3.metric("Pending", stats.get("pending", 0))
        c4.metric("Sent", stats.get("sent", 0))

        c5, c6, c7, c8 = st.columns(4)
        c5.metric("Replied", stats.get("replied", 0))
        c6.metric("Interview", stats.get("interview", 0))
        try:
            avg = db.avg_match_score()
            high = db.count_high_match_contacts(0.5)
        except Exception:
            avg, high = 0.0, 0
        c7.metric("Avg Match Score", f"{avg:.2f}")
        c8.metric("High Match (>0.5)", high)

    # â”€â”€ Reply Inbox â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    with tabs[1]:
        rows = fetch_rows(
            conn,
            "SELECT oe.id, c.name AS company_name, ct.email, oe.reply_snippet, oe.status "
            "FROM outreach_emails oe "
            "JOIN contacts ct ON oe.contact_id = ct.id "
            "JOIN companies c ON ct.company_id = c.id "
            "WHERE oe.status IN ('replied', 'rejected') "
            "ORDER BY oe.sent_at DESC",
        )

        if not rows:
            st.info("No replied/rejected emails yet.")
        for row in rows:
            with st.expander(f"{row['company_name']} | {row['email']} | {row['status']}"):
                snippet = row.get("reply_snippet", "") or ""
                st.write(snippet if snippet else "_(no reply body stored)_")
                col_a, col_b, col_c = st.columns([2, 2, 2])
                if col_a.button("Mark as Interview", key=f"interview_{row['id']}"):
                    with conn:
                        conn.execute(
                            "UPDATE outreach_emails SET status = 'interview' WHERE id = ?",
                            (row["id"],),
                        )
                    st.success(f"Email {row['id']} marked as interview")
                choice = col_b.selectbox(
                    "Set status",
                    options=["interview", "rejected", "replied"],
                    key=f"status_{row['id']}",
                )
                if col_c.button("Apply", key=f"apply_{row['id']}"):
                    with conn:
                        conn.execute(
                            "UPDATE outreach_emails SET status = ? WHERE id = ?",
                            (choice, row["id"]),
                        )
                    st.success(f"Updated email {row['id']} to {choice}")

    # â”€â”€ Export â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    with tabs[2]:
        export_rows = db.get_export_rows()
        csv_string = to_csv_string(export_rows)
        st.download_button(
            "Export CSV",
            data=csv_string,
            file_name="outreach_export.csv",
            mime="text/csv",
        )

    # â”€â”€ Pipeline Control â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    with tabs[3]:
        st.write("Trigger individual pipeline steps. Output streams below.")
        last_run = st.session_state.get("last_run", {})

        steps = [
            ("Scrape YC",        ["scrape"]),
            ("Scrape India",     ["scrape-india"]),
            ("Scrape Crunchbase", ["scrape-crunchbase"]),
            ("Scrape LinkedIn",  ["scrape-linkedin"]),
            ("Scrape GitHub Trending", ["scrape-github-trending"]),
            ("Enrich",           ["enrich"]),
            ("Find Emails",      ["find-emails"]),
            ("Generate",         ["generate"]),
            ("Track Replies",    ["track"]),
        ]

        dry_run = st.checkbox("Dry-run (for Send)", value=True)
        output_box = st.empty()

        cols = st.columns(3)
        for idx, (label, args) in enumerate(steps):
            col = cols[idx % 3]
            key = " ".join(args)
            last = last_run.get(key, "â€”")
            if col.button(f"{label}\n(last: {last})", key=f"step_{key}"):
                run_pipeline_step(args, output_box)

        # Send is a special case (dry-run flag)
        send_args = ["send", "--dry-run"] if dry_run else ["send"]
        if st.button(f"Send {'(dry-run)' if dry_run else ''}\n(last: {last_run.get(' '.join(send_args), 'â€”')})",
                     key="step_send"):
            run_pipeline_step(send_args, output_box)

    conn.close()


if __name__ == "__main__":
    main()
