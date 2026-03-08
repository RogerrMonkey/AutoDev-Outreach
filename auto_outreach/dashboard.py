"""Streamlit dashboard for AutoDev Outreach.

Run via:  python -m streamlit run auto_outreach/dashboard.py
Or:       python outreach.py dashboard
"""

import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

try:
    import streamlit as st
except ImportError:
    raise SystemExit("Streamlit is not installed. Run: pip install streamlit>=1.30.0")


DB_PATH = Path(__file__).parent.parent / "outreach.db"


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def _fetchval(conn: sqlite3.Connection, sql: str, default=0):
    """Fetch a single scalar value."""
    try:
        row = conn.execute(sql).fetchone()
        return row[0] if row else default
    except sqlite3.OperationalError:
        return default


def _fetchall_safe(conn: sqlite3.Connection, sql: str) -> list[dict]:
    """Fetch all rows as dicts, return empty list on error."""
    try:
        rows = conn.execute(sql).fetchall()
        return [dict(r) for r in rows]
    except sqlite3.OperationalError:
        return []


def main() -> None:
    st.set_page_config(page_title="AutoDev Outreach", page_icon="📧", layout="wide")
    st.title("📧 AutoDev Outreach Dashboard")

    if not DB_PATH.exists():
        st.warning("Database not found. Run the pipeline first (`python outreach.py run`).")
        return

    conn = get_connection()

    # ═══════════════════════════════════════════════════════════
    # SECTION 1: Key Metrics (top row)
    # ═══════════════════════════════════════════════════════════
    companies = _fetchval(conn, "SELECT COUNT(*) FROM companies")
    contacts = _fetchval(conn, "SELECT COUNT(*) FROM contacts")
    total_emails = _fetchval(conn, "SELECT COUNT(*) FROM outreach_emails")
    pending = _fetchval(conn, "SELECT COUNT(*) FROM outreach_emails WHERE status='pending'")
    sent = _fetchval(conn, "SELECT COUNT(*) FROM outreach_emails WHERE status='sent'")
    replied = _fetchval(conn, "SELECT COUNT(*) FROM outreach_emails WHERE status='replied'")
    interviews = _fetchval(conn, "SELECT COUNT(*) FROM outreach_emails WHERE status='interview'")
    rejected = _fetchval(conn, "SELECT COUNT(*) FROM outreach_emails WHERE status='rejected'")

    col1, col2, col3, col4, col5, col6 = st.columns(6)
    col1.metric("🏢 Companies", companies)
    col2.metric("👤 Contacts", contacts)
    col3.metric("📨 Total Emails", total_emails)
    col4.metric("⏳ Pending", pending)
    col5.metric("✅ Sent", sent)
    col6.metric("💬 Replied", replied)

    st.divider()

    # ═══════════════════════════════════════════════════════════
    # SECTION 2: Response & Conversion Rates
    # ═══════════════════════════════════════════════════════════
    st.subheader("📊 Response & Conversion Rates")

    delivered = sent + replied + interviews + rejected
    reply_rate = (replied + interviews + rejected) / delivered * 100 if delivered > 0 else 0
    interview_rate = interviews / delivered * 100 if delivered > 0 else 0

    today = datetime.now().strftime("%Y-%m-%d")
    sent_today = _fetchval(conn, f"SELECT COUNT(*) FROM outreach_emails WHERE sent_at LIKE '{today}%' AND status != 'pending'")

    r1, r2, r3, r4 = st.columns(4)
    r1.metric("Reply Rate", f"{reply_rate:.1f}%")
    r2.metric("Interview Rate", f"{interview_rate:.1f}%")
    r3.metric("📅 Sent Today", sent_today)
    r4.metric("🚫 Rejected", rejected)

    st.divider()

    # ═══════════════════════════════════════════════════════════
    # SECTION 3: Email Status Breakdown + Pipeline Funnel
    # ═══════════════════════════════════════════════════════════
    left_col, right_col = st.columns(2)

    with left_col:
        st.subheader("📬 Email Status Breakdown")
        status_rows = _fetchall_safe(conn,
            "SELECT status, COUNT(*) as count FROM outreach_emails GROUP BY status ORDER BY count DESC"
        )
        if status_rows:
            status_data = {r["status"]: r["count"] for r in status_rows}
            st.bar_chart(status_data)
        else:
            st.info("No emails generated yet.")

    with right_col:
        st.subheader("🔄 Pipeline Funnel")
        enriched = _fetchval(conn, "SELECT COUNT(*) FROM companies WHERE product_description IS NOT NULL AND product_description != ''")
        with_contacts = _fetchval(conn, "SELECT COUNT(DISTINCT company_id) FROM contacts")
        with_emails = _fetchval(conn, "SELECT COUNT(DISTINCT ct.company_id) FROM contacts ct JOIN outreach_emails oe ON ct.id = oe.contact_id")

        funnel = {
            "Scraped": companies,
            "Enriched": enriched,
            "Has Contacts": with_contacts,
            "Emails Sent": with_emails,
            "Replied": replied + interviews,
            "Interviews": interviews,
        }
        st.bar_chart(funnel)

    st.divider()

    # ═══════════════════════════════════════════════════════════
    # SECTION 4: Sending Activity Over Time
    # ═══════════════════════════════════════════════════════════
    st.subheader("📈 Sending Activity (Last 30 Days)")
    thirty_days_ago = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")
    daily_sends = _fetchall_safe(conn,
        f"SELECT DATE(sent_at) as date, COUNT(*) as count "
        f"FROM outreach_emails WHERE sent_at >= '{thirty_days_ago}' AND status != 'pending' "
        f"GROUP BY DATE(sent_at) ORDER BY date"
    )
    if daily_sends:
        chart_data = {r["date"]: r["count"] for r in daily_sends}
        st.line_chart(chart_data)
    else:
        st.info("No sending activity in the last 30 days.")

    st.divider()

    # ═══════════════════════════════════════════════════════════
    # SECTION 5: Open/Click Tracking Analytics
    # ═══════════════════════════════════════════════════════════
    st.subheader("📡 Email Open & Click Tracking")
    tracked_emails = _fetchval(conn, "SELECT COUNT(*) FROM outreach_emails WHERE tracking_id IS NOT NULL AND tracking_id != ''")
    opened_emails = _fetchval(conn, "SELECT COUNT(*) FROM outreach_emails WHERE open_count > 0")
    clicked_emails = _fetchval(conn, "SELECT COUNT(*) FROM outreach_emails WHERE click_count > 0")
    total_opens = _fetchval(conn, "SELECT COALESCE(SUM(open_count), 0) FROM outreach_emails")
    total_clicks = _fetchval(conn, "SELECT COALESCE(SUM(click_count), 0) FROM outreach_emails")

    open_rate = opened_emails / tracked_emails * 100 if tracked_emails > 0 else 0
    click_rate = clicked_emails / tracked_emails * 100 if tracked_emails > 0 else 0

    t1, t2, t3, t4, t5 = st.columns(5)
    t1.metric("📨 Tracked Emails", tracked_emails)
    t2.metric("👁️ Unique Opens", opened_emails)
    t3.metric("Open Rate", f"{open_rate:.1f}%")
    t4.metric("🖱️ Unique Clicks", clicked_emails)
    t5.metric("Click Rate", f"{click_rate:.1f}%")

    # Link click breakdown
    link_clicks = _fetchall_safe(conn,
        "SELECT link_name, COUNT(*) as clicks "
        "FROM link_clicks GROUP BY link_name ORDER BY clicks DESC"
    )
    if link_clicks:
        lc_col, lo_col = st.columns(2)
        with lc_col:
            st.markdown("**Link Click Breakdown**")
            lc_data = {r["link_name"]: r["clicks"] for r in link_clicks}
            st.bar_chart(lc_data)
        with lo_col:
            st.markdown("**Most Opened Emails**")
            top_opened = _fetchall_safe(conn,
                "SELECT c.name AS company, oe.subject, oe.open_count, oe.click_count "
                "FROM outreach_emails oe "
                "JOIN contacts ct ON oe.contact_id = ct.id "
                "JOIN companies c ON ct.company_id = c.id "
                "WHERE oe.open_count > 0 ORDER BY oe.open_count DESC LIMIT 10"
            )
            if top_opened:
                st.dataframe(top_opened, use_container_width=True)

    st.divider()

    # ═══════════════════════════════════════════════════════════
    # SECTION 6: Subject Line Performance
    # ═══════════════════════════════════════════════════════════
    st.subheader("📝 Subject Line Performance")
    subject_perf = _fetchall_safe(conn,
        "SELECT subject, COUNT(*) as sent_count, "
        "SUM(CASE WHEN status IN ('replied','interview') THEN 1 ELSE 0 END) as replies, "
        "SUM(CASE WHEN open_count > 0 THEN 1 ELSE 0 END) as opens, "
        "SUM(CASE WHEN click_count > 0 THEN 1 ELSE 0 END) as clicks "
        "FROM outreach_emails WHERE status != 'pending' "
        "GROUP BY subject ORDER BY replies DESC, sent_count DESC"
    )
    if subject_perf:
        st.dataframe(subject_perf, use_container_width=True)
    else:
        st.info("No sent emails yet — send some to see subject line performance.")

    st.divider()

    # ═══════════════════════════════════════════════════════════
    # SECTION 7: Company Source Breakdown
    # ═══════════════════════════════════════════════════════════
    st.subheader("🌐 Company Source Breakdown")
    # Estimate source from yc_slug presence and location
    yc_count = _fetchval(conn, "SELECT COUNT(*) FROM companies WHERE yc_slug IS NOT NULL AND yc_slug != ''")
    india_count = _fetchval(conn, "SELECT COUNT(*) FROM companies WHERE location LIKE '%India%'")
    other_count = companies - yc_count - india_count
    if other_count < 0:
        other_count = 0

    src_data = {
        "YC Directory": yc_count,
        "India Startups": india_count,
        "Crunchbase / LinkedIn / Other": other_count,
    }
    sc1, sc2 = st.columns(2)
    with sc1:
        st.bar_chart(src_data)
    with sc2:
        st.markdown(f"""
        | Source | Companies |
        |--------|-----------|
        | YC Directory | {yc_count} |
        | India Startups | {india_count} |
        | Other (Crunchbase, LinkedIn) | {other_count} |
        | **Total** | **{companies}** |
        """)

    st.divider()

    # ═══════════════════════════════════════════════════════════
    # SECTION 8: Industry Distribution + Location Distribution
    # ═══════════════════════════════════════════════════════════
    ind_col, loc_col = st.columns(2)

    with ind_col:
        st.subheader("🏭 Industry Distribution")
        industries = _fetchall_safe(conn,
            "SELECT industry, COUNT(*) as count FROM companies WHERE industry IS NOT NULL AND industry != '' "
            "GROUP BY industry ORDER BY count DESC LIMIT 15"
        )
        if industries:
            ind_data = {r["industry"]: r["count"] for r in industries}
            st.bar_chart(ind_data)
        else:
            st.info("No industry data yet.")

    with loc_col:
        st.subheader("🌍 Location Distribution")
        locations = _fetchall_safe(conn,
            "SELECT location, COUNT(*) as count FROM companies WHERE location IS NOT NULL AND location != '' "
            "GROUP BY location ORDER BY count DESC LIMIT 15"
        )
        if locations:
            loc_data = {r["location"]: r["count"] for r in locations}
            st.bar_chart(loc_data)
        else:
            st.info("No location data yet.")

    st.divider()

    # ═══════════════════════════════════════════════════════════
    # SECTION 9: Hiring Companies
    # ═══════════════════════════════════════════════════════════
    st.subheader("🔥 Companies Actively Hiring")
    hiring = _fetchall_safe(conn,
        "SELECT name, website, industry, location, founder_name "
        "FROM companies WHERE is_hiring = 1 ORDER BY name"
    )
    if hiring:
        st.dataframe(hiring, use_container_width=True)
    else:
        st.info("No hiring companies detected yet — run enrichment.")

    st.divider()

    # ═══════════════════════════════════════════════════════════
    # SECTION 10: Tech Match Scores (Top Matches)
    # ═══════════════════════════════════════════════════════════
    st.subheader("🎯 Top Tech Match Scores")
    scores = _fetchall_safe(conn,
        "SELECT c.name, c.website, c.keywords, ct.match_score, ct.email "
        "FROM contacts ct JOIN companies c ON ct.company_id = c.id "
        "WHERE ct.match_score > 0 ORDER BY ct.match_score DESC LIMIT 25"
    )
    if scores:
        st.dataframe(scores, use_container_width=True)
    else:
        st.info("No match scores computed yet — run email discovery.")

    st.divider()

    # ═══════════════════════════════════════════════════════════
    # SECTION 11: Follow-up Stats
    # ═══════════════════════════════════════════════════════════
    st.subheader("🔁 Follow-up Statistics")
    fu_total = _fetchval(conn, "SELECT COUNT(*) FROM outreach_emails WHERE is_followup = 1")
    fu_sent = _fetchval(conn, "SELECT COUNT(*) FROM outreach_emails WHERE is_followup = 1 AND status IN ('sent','replied','interview','rejected')")
    fu_replied = _fetchval(conn, "SELECT COUNT(*) FROM outreach_emails WHERE is_followup = 1 AND status IN ('replied','interview')")

    f1, f2, f3 = st.columns(3)
    f1.metric("Follow-ups Generated", fu_total)
    f2.metric("Follow-ups Sent", fu_sent)
    f3.metric("Follow-up Replies", fu_replied)

    # Follow-up breakdown by number
    fu_breakdown = _fetchall_safe(conn,
        "SELECT followup_number, COUNT(*) as count, "
        "SUM(CASE WHEN status IN ('replied','interview') THEN 1 ELSE 0 END) as replies "
        "FROM outreach_emails WHERE is_followup = 1 "
        "GROUP BY followup_number ORDER BY followup_number"
    )
    if fu_breakdown:
        st.table(fu_breakdown)

    st.divider()

    # ═══════════════════════════════════════════════════════════
    # SECTION 12: Contact Source Breakdown
    # ═══════════════════════════════════════════════════════════
    st.subheader("🔍 Contact Source Breakdown")
    sources = _fetchall_safe(conn,
        "SELECT source, COUNT(*) as count, ROUND(AVG(confidence_score), 2) as avg_confidence "
        "FROM contacts GROUP BY source ORDER BY count DESC"
    )
    if sources:
        src_col, conf_col = st.columns(2)
        with src_col:
            src_data = {r["source"] or "unknown": r["count"] for r in sources}
            st.bar_chart(src_data)
        with conf_col:
            st.table(sources)
    else:
        st.info("No contacts found yet.")

    st.divider()

    # ═══════════════════════════════════════════════════════════
    # SECTION 13-a: Recent Emails (Detailed Table)
    # ═══════════════════════════════════════════════════════════
    st.subheader("📋 Recent Emails")
    recent = _fetchall_safe(conn,
        "SELECT c.name AS company, ct.email, oe.subject, oe.status, "
        "oe.is_followup, oe.followup_number, oe.created_at, oe.sent_at "
        "FROM outreach_emails oe "
        "JOIN contacts ct ON oe.contact_id = ct.id "
        "JOIN companies c ON ct.company_id = c.id "
        "ORDER BY oe.created_at DESC LIMIT 50"
    )
    if recent:
        st.dataframe(recent, use_container_width=True)
    else:
        st.info("No emails generated yet.")

    st.divider()

    # ═══════════════════════════════════════════════════════════
    # SECTION 13: Successful Email Patterns
    # ═══════════════════════════════════════════════════════════
    st.subheader("🏆 Successful Email Patterns")
    patterns = _fetchall_safe(conn,
        "SELECT company_name, industry, subject, word_count, body_snippet "
        "FROM successful_patterns ORDER BY rowid DESC LIMIT 15"
    )
    if patterns:
        st.markdown(f"**{len(patterns)} successful patterns** captured from replied/interview emails")
        for p in patterns:
            with st.container():
                st.markdown(f"**{p['company_name']}** ({p.get('industry', 'N/A')}) — *{p['subject']}* ({p['word_count']} words)")
                st.code(p["body_snippet"], language=None)
                st.markdown("---")
    else:
        st.info("No successful patterns yet — patterns are captured when emails receive replies or interviews.")

    st.divider()

    # ═══════════════════════════════════════════════════════════
    # SECTION 14: RAG Enrichment Coverage
    # ═══════════════════════════════════════════════════════════
    st.subheader("🧠 RAG Enrichment Coverage")
    rag_total = _fetchval(conn, "SELECT COUNT(*) FROM company_embeddings")
    rag_pct = rag_total / companies * 100 if companies > 0 else 0

    rg1, rg2 = st.columns(2)
    rg1.metric("Companies with RAG Data", rag_total)
    rg2.metric("RAG Coverage", f"{rag_pct:.1f}%")

    if rag_total > 0:
        rag_sample = _fetchall_safe(conn,
            "SELECT c.name, SUBSTR(ce.full_text, 1, 200) as preview "
            "FROM company_embeddings ce "
            "JOIN companies c ON ce.company_id = c.id "
            "ORDER BY ce.rowid DESC LIMIT 5"
        )
        if rag_sample:
            with st.expander("Preview RAG Data (latest 5)", expanded=False):
                for r in rag_sample:
                    st.markdown(f"**{r['name']}**")
                    st.text(r["preview"] + "...")
                    st.markdown("---")

    st.divider()

    # ═══════════════════════════════════════════════════════════
    # SECTION 15: All Companies Table
    # ═══════════════════════════════════════════════════════════
    with st.expander("📑 All Companies (click to expand)", expanded=False):
        all_companies = _fetchall_safe(conn,
            "SELECT name, website, industry, location, founder_name, is_hiring, "
            "keywords, scraped_at FROM companies ORDER BY scraped_at DESC"
        )
        if all_companies:
            st.dataframe(all_companies, use_container_width=True)
        else:
            st.info("No companies scraped yet.")

    # ═══════════════════════════════════════════════════════════
    # SECTION 16: Email Preview
    # ═══════════════════════════════════════════════════════════
    with st.expander("👀 Preview Email Bodies (click to expand)", expanded=False):
        preview_emails = _fetchall_safe(conn,
            "SELECT c.name AS company, ct.email, oe.subject, oe.body, oe.status "
            "FROM outreach_emails oe "
            "JOIN contacts ct ON oe.contact_id = ct.id "
            "JOIN companies c ON ct.company_id = c.id "
            "ORDER BY oe.created_at DESC LIMIT 20"
        )
        if preview_emails:
            for em in preview_emails:
                status_icon = {"pending": "⏳", "sent": "✅", "replied": "💬", "interview": "🎉", "rejected": "❌"}.get(em["status"], "❓")
                with st.container():
                    st.markdown(f"**{status_icon} {em['company']}** → {em['email']}")
                    st.markdown(f"*Subject: {em['subject']}*")
                    st.code(em["body"], language=None)
                    st.markdown("---")
        else:
            st.info("No emails to preview.")

    conn.close()

    st.caption("AutoDev Outreach Dashboard • Data refreshes on page reload")


if __name__ == "__main__":
    main()
