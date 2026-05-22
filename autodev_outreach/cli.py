#!/usr/bin/env python3
"""AutoDev Outreach â€” CLI entry point for automated job outreach system."""

import argparse
import csv
import json
import logging
import sys
from datetime import datetime
from pathlib import Path

from autodev_outreach.core.config import load_config


def setup_logging(log_level: str, log_file: str) -> None:
    """Configure logging to both console and file."""
    level = getattr(logging, log_level.upper(), logging.INFO)

    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Console handler
    console = logging.StreamHandler(sys.stdout)
    console.setLevel(level)
    console.setFormatter(formatter)

    # File handler
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setLevel(level)
    file_handler.setFormatter(formatter)

    root = logging.getLogger()
    root.setLevel(level)
    root.addHandler(console)
    root.addHandler(file_handler)


def cmd_scrape(args: argparse.Namespace) -> None:
    """Scrape companies from YC directory."""
    config = load_config()
    from autodev_outreach.core.database import OutreachDB
    from autodev_outreach.scrapers.yc import YCScraper

    db = OutreachDB(config.db_path)
    scraper = YCScraper(config, db)
    max_co = args.max if hasattr(args, "max") and args.max else config.scraper_max_companies
    batch = args.batch if hasattr(args, "batch") else ""
    if not batch:
        batch = config.scraper_default_yc_batch
    added = scraper.scrape(max_companies=max_co, batch=batch)
    print(f"Scraping complete: {added} new companies added")


def cmd_scrape_india(args: argparse.Namespace) -> None:
    """Scrape companies from Indian startup directories."""
    config = load_config()
    from autodev_outreach.core.database import OutreachDB
    from autodev_outreach.scrapers.india import IndiaScraper

    db = OutreachDB(config.db_path)
    scraper = IndiaScraper(config, db)
    max_co = args.max if hasattr(args, "max") and args.max else config.scraper_max_companies
    added = scraper.scrape(max_companies=max_co)
    print(f"India scrape complete: {added} new companies added")


def cmd_scrape_crunchbase(args: argparse.Namespace) -> None:
    """Scrape companies from Crunchbase."""
    config = load_config()
    from autodev_outreach.core.database import OutreachDB
    from autodev_outreach.scrapers.crunchbase import CrunchbaseScraper

    db = OutreachDB(config.db_path)
    scraper = CrunchbaseScraper(config, db)
    max_co = args.max if hasattr(args, "max") and args.max else config.scraper_max_companies
    added = scraper.scrape(max_companies=max_co)
    print(f"Crunchbase scrape complete: {added} new companies added")


def cmd_scrape_linkedin(args: argparse.Namespace) -> None:
    """Scrape companies from LinkedIn sources."""
    config = load_config()
    from autodev_outreach.core.database import OutreachDB
    from autodev_outreach.scrapers.linkedin import LinkedInScraper

    db = OutreachDB(config.db_path)
    scraper = LinkedInScraper(config, db)
    max_co = args.max if hasattr(args, "max") and args.max else config.scraper_max_companies
    added = scraper.scrape(max_companies=max_co)
    print(f"LinkedIn scrape complete: {added} new companies added")


def cmd_scrape_github_trending(args: argparse.Namespace) -> None:
    """Scrape companies behind trending GitHub repos."""
    config = load_config()
    from autodev_outreach.core.database import OutreachDB
    from autodev_outreach.scrapers.github_trending import GitHubTrendingScraper

    db = OutreachDB(config.db_path)
    scraper = GitHubTrendingScraper(config, db)
    max_co = args.max if hasattr(args, "max") and args.max else config.scraper_max_companies
    added = scraper.scrape(max_companies=max_co)
    print(f"GitHub Trending scrape complete: {added} new companies added")


def cmd_enrich(args: argparse.Namespace) -> None:
    """Enrich company data from websites."""
    config = load_config()
    from autodev_outreach.core.database import OutreachDB
    from autodev_outreach.pipeline.enricher import WebsiteEnricher

    db = OutreachDB(config.db_path)
    enricher = WebsiteEnricher(config, db)
    count = enricher.enrich_all()
    print(f"Enrichment complete: {count} companies enriched")


def cmd_find_emails(args: argparse.Namespace) -> None:
    """Discover email addresses for companies."""
    config = load_config()
    from autodev_outreach.core.database import OutreachDB
    from autodev_outreach.pipeline.email_finder import EmailFinder

    db = OutreachDB(config.db_path)
    finder = EmailFinder(config, db)
    count = finder.find_all()
    print(f"Email discovery complete: {count} contacts added")


def cmd_find_founder_emails(args: argparse.Namespace) -> None:
    """Find founder/team emails for a specific company/domain."""
    config = load_config()
    from autodev_outreach.core.database import OutreachDB
    from autodev_outreach.pipeline.email_finder import EmailFinder

    db = OutreachDB(config.db_path)
    finder = EmailFinder(config, db)

    company_name = (args.company or "").strip()
    domain = (args.domain or "").strip()
    yc_slug = ""
    company_id = None

    if company_name and not domain:
        company = db.get_company_by_name(company_name)
        if company:
            domain = company.get("website", "")
            yc_slug = company.get("yc_slug", "") or ""
            company_id = company.get("id")

    if not domain:
        print("Error: provide --domain, or --company that exists in the database")
        sys.exit(1)

    results = finder.find_founder_emails(domain=domain, company_name=company_name, yc_slug=yc_slug)
    if not results:
        print("No founder/team emails found")
        return

    print(f"Found {len(results)} candidate emails")
    for item in results:
        email_value = item.get("email", "")
        conf = float(item.get("confidence", 0.0))
        role = item.get("role", "")
        source = item.get("source", "")
        print(f"- {email_value} | confidence={conf:.2f} | role={role} | source={source}")

    if args.save and company_id:
        saved = 0
        for item in results:
            result = db.add_contact(
                company_id=company_id,
                email=str(item.get("email", "")),
                role=str(item.get("role", "")),
                confidence_score=float(item.get("confidence", 0.5)),
                source=str(item.get("source", "manual_lookup")),
            )
            if result is not None:
                saved += 1
        print(f"Saved {saved} contacts")
    elif args.save and not company_id:
        print("--save skipped: company could not be resolved in DB")


def cmd_generate(args: argparse.Namespace) -> None:
    """Generate personalized emails via LLM."""
    config = load_config()
    from autodev_outreach.core.database import OutreachDB
    from autodev_outreach.pipeline.generator import EmailGenerator

    db = OutreachDB(config.db_path)
    generator = EmailGenerator(config, db)
    max_count = getattr(args, "max", 0) or 0
    count = generator.generate_all(max_count=max_count)
    print(f"Generation complete: {count} emails created")


def cmd_send(args: argparse.Namespace) -> None:
    """Send pending emails via SMTP."""
    config = load_config()
    from autodev_outreach.core.database import OutreachDB
    from autodev_outreach.pipeline.sender import EmailSender

    db = OutreachDB(config.db_path)
    sender = EmailSender(config, db)
    dry_run = hasattr(args, "dry_run") and args.dry_run
    count = sender.send_pending(dry_run=dry_run)
    prefix = "[DRY RUN] " if dry_run else ""
    print(f"{prefix}Send complete: {count} emails {'previewed' if dry_run else 'sent'}")


def cmd_track(args: argparse.Namespace) -> None:
    """Check for replies via IMAP."""
    config = load_config()
    from autodev_outreach.core.database import OutreachDB
    from autodev_outreach.pipeline.monitor import ReplyMonitor

    db = OutreachDB(config.db_path)
    monitor = ReplyMonitor(config, db)
    count = monitor.check_replies()
    print(f"Reply check complete: {count} new replies detected")


def cmd_stats(args: argparse.Namespace) -> None:
    """Show outreach statistics."""
    config = load_config()
    from autodev_outreach.core.database import OutreachDB

    db = OutreachDB(config.db_path)
    stats = db.get_stats()

    print("\n" + "=" * 40)
    print("  AutoDev Outreach â€” Statistics")
    print("=" * 40)
    print(f"  Companies:       {stats['companies']}")
    print(f"  Contacts:        {stats['contacts']}")
    print(f"  Total Emails:    {stats['total_emails']}")
    print("-" * 40)
    print(f"  Pending:         {stats['pending']}")
    print(f"  Sent:            {stats['sent']}")
    print(f"  Replied:         {stats['replied']}")
    print(f"  Interview:       {stats['interview']}")
    print(f"  Rejected:        {stats['rejected']}")
    print("-" * 40)
    print(f"  Follow-ups:      {stats['followups']}")
    print(f"  Hiring:          {stats['hiring_companies']}")
    print(f"  Sent Today:      {stats['sent_today']}")
    print("=" * 40 + "\n")


def cmd_followup(args: argparse.Namespace) -> None:
    """Generate and optionally send follow-up emails."""
    config = load_config()
    from autodev_outreach.core.database import OutreachDB
    from autodev_outreach.pipeline.generator import EmailGenerator
    from autodev_outreach.pipeline.sender import EmailSender

    db = OutreachDB(config.db_path)
    generator = EmailGenerator(config, db)
    count = generator.generate_followups()
    print(f"Follow-up generation complete: {count} follow-up emails created")

    if count > 0 and not (hasattr(args, "no_send") and args.no_send):
        dry_run = hasattr(args, "dry_run") and args.dry_run
        sender = EmailSender(config, db)
        sent = sender.send_pending(dry_run=dry_run)
        prefix = "[DRY RUN] " if dry_run else ""
        print(f"{prefix}Sent {sent} follow-up emails")


def cmd_dashboard(args: argparse.Namespace) -> None:
    """Launch the Streamlit dashboard."""
    import subprocess
    import sys
    dashboard_path = Path(__file__).parent / "dashboard.py"
    if not dashboard_path.exists():
        print("Dashboard not found. Ensure autodev_outreach/dashboard.py exists.")
        sys.exit(1)
    subprocess.run([sys.executable, "-m", "streamlit", "run", str(dashboard_path)], check=False)


def cmd_tracking(args: argparse.Namespace) -> None:
    """Start the tracking server for open/click analytics."""
    config = load_config()
    from autodev_outreach.core.database import OutreachDB
    from autodev_outreach.tracking_server import create_tracking_server

    db = OutreachDB(config.db_path)
    port = args.port if hasattr(args, "port") else 8321
    server = create_tracking_server(db, port)
    print(f"Tracking server running on http://localhost:{port}")
    print("Endpoints:")
    print(f"  GET /open/<tracking_id>       â†’ tracking pixel")
    print(f"  GET /click/<id>/<name>?url=   â†’ link redirect")
    print(f"  GET /stats                    â†’ JSON stats")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
        server.server_close()


def cmd_run(args: argparse.Namespace) -> None:
    """Run the full outreach pipeline."""
    logger = logging.getLogger(__name__)
    config = load_config()
    from autodev_outreach.core.database import OutreachDB
    from autodev_outreach.scrapers.yc import YCScraper
    from autodev_outreach.pipeline.enricher import WebsiteEnricher
    from autodev_outreach.pipeline.email_finder import EmailFinder
    from autodev_outreach.pipeline.generator import EmailGenerator
    from autodev_outreach.pipeline.sender import EmailSender
    from autodev_outreach.pipeline.monitor import ReplyMonitor

    db = OutreachDB(config.db_path)
    dry_run = hasattr(args, "dry_run") and args.dry_run

    # Keep successful_patterns lean (most recent 50) so the LLM prompt-builder
    # doesn't drift toward stale examples over time.
    db.prune_successful_patterns(keep=50)

    print("\nStarting full outreach pipeline...\n")

    # Step 1: Scrape YC
    print("[1/10] Scraping YC companies...")
    scraper = YCScraper(config, db)
    batch = args.batch if hasattr(args, "batch") else ""
    if not batch:
        batch = config.scraper_default_yc_batch
    added = scraper.scrape(batch=batch)
    print(f"  â†’ {added} new YC companies\n")

    # Step 2: Scrape Indian startups
    print("[2/10] Scraping Indian startup directories...")
    from autodev_outreach.scrapers.india import IndiaScraper
    india_scraper = IndiaScraper(config, db)
    india_added = india_scraper.scrape()
    print(f"  â†’ {india_added} new Indian companies\n")

    # Step 3: Scrape Crunchbase
    print("[3/10] Scraping Crunchbase companies...")
    from autodev_outreach.scrapers.crunchbase import CrunchbaseScraper
    cb_scraper = CrunchbaseScraper(config, db)
    cb_added = cb_scraper.scrape()
    print(f"  â†’ {cb_added} new Crunchbase companies\n")

    # Step 4: Scrape LinkedIn
    print("[4/10] Scraping LinkedIn companies...")
    from autodev_outreach.scrapers.linkedin import LinkedInScraper
    li_scraper = LinkedInScraper(config, db)
    li_added = li_scraper.scrape()
    print(f"  â†’ {li_added} new LinkedIn companies\n")

    # Step 5: Enrich
    print("[5/10] Enriching company data...")
    enricher = WebsiteEnricher(config, db)
    enriched = enricher.enrich_all()
    print(f"  â†’ {enriched} companies enriched\n")

    # Step 6: Find emails
    print("[6/10] Discovering emails...")
    finder = EmailFinder(config, db)
    contacts = finder.find_all()
    print(f"  â†’ {contacts} contacts found\n")

    # Step 7: Generate emails
    print("[7/10] Generating personalized emails...")
    generator = EmailGenerator(config, db)
    generated = generator.generate_all()
    print(f"  â†’ {generated} emails generated\n")

    # Step 8: Send
    print("[8/10] Sending emails...")
    sender = EmailSender(config, db)
    sent = sender.send_pending(dry_run=dry_run)
    prefix = "[DRY RUN] " if dry_run else ""
    print(f"  â†’ {prefix}{sent} emails {'previewed' if dry_run else 'sent'}\n")

    # Step 9: Check replies
    print("[9/10] Checking for replies...")
    monitor = ReplyMonitor(config, db)
    replies = monitor.check_replies()
    print(f"  â†’ {replies} new replies\n")

    # Step 10: Follow-ups
    print("[10/10] Generating follow-ups...")
    followups = generator.generate_followups()
    if followups > 0:
        sent_fu = sender.send_pending(dry_run=dry_run)
        print(f"  â†’ {followups} follow-ups generated, {prefix}{sent_fu} sent\n")
    else:
        print("  â†’ No follow-ups needed\n")

    # Final stats
    cmd_stats(args)
    print("âœ… Pipeline complete!")


def cmd_reset(args: argparse.Namespace) -> None:
    """Wipe a single pipeline stage's table. Requires --confirm to actually run."""
    config = load_config()
    from autodev_outreach.core.database import OutreachDB

    if not args.confirm:
        print("Error: reset requires --confirm")
        sys.exit(1)

    db = OutreachDB(config.db_path)
    db.reset_stage(args.stage)
    print(f"Reset complete for stage: {args.stage}")


def _export_rows(fmt: str, rows: list[dict[str, object]]) -> Path:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = Path(f"outreach_export_{stamp}.{fmt}")

    if fmt == "json":
        out_path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
        return out_path

    fieldnames = list(rows[0].keys()) if rows else [
        "email_id", "status", "send_attempts", "subject", "body", "created_at", "sent_at",
        "contact_email", "role", "source", "company_name", "company_website",
    ]
    with open(out_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return out_path


def cmd_export(args: argparse.Namespace) -> None:
    """Dump all outreach rows to a timestamped CSV or JSON file in the cwd."""
    config = load_config()
    from autodev_outreach.core.database import OutreachDB

    db = OutreachDB(config.db_path)
    rows = db.get_export_rows()
    out_path = _export_rows(args.format, rows)
    print(f"Exported {len(rows)} rows to {out_path}")


def main() -> None:
    """argparse entry point â€” dispatches the chosen subcommand."""
    parser = argparse.ArgumentParser(
        prog="outreach",
        description="AutoDev Outreach â€” Automated Job Outreach System",
    )

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # scrape
    p_scrape = subparsers.add_parser("scrape", help="Scrape companies from YC directory")
    p_scrape.add_argument("--max", type=int, default=0, help="Max companies to scrape")
    p_scrape.add_argument("--batch", type=str, default="", help="YC batch filter; comma-separate for multiple (e.g. 'W2025,S2024,W2024')")
    p_scrape.set_defaults(func=cmd_scrape)

    # scrape-india
    p_india = subparsers.add_parser("scrape-india", help="Scrape Indian startup directories")
    p_india.add_argument("--max", type=int, default=0, help="Max companies to scrape")
    p_india.set_defaults(func=cmd_scrape_india)

    # scrape-crunchbase
    p_cb = subparsers.add_parser("scrape-crunchbase", help="Scrape Crunchbase companies")
    p_cb.add_argument("--max", type=int, default=0, help="Max companies to scrape")
    p_cb.set_defaults(func=cmd_scrape_crunchbase)

    # scrape-linkedin
    p_li = subparsers.add_parser("scrape-linkedin", help="Scrape LinkedIn company sources")
    p_li.add_argument("--max", type=int, default=0, help="Max companies to scrape")
    p_li.set_defaults(func=cmd_scrape_linkedin)

    # scrape-github-trending
    p_ght = subparsers.add_parser("scrape-github-trending", help="Scrape orgs behind trending GitHub repos")
    p_ght.add_argument("--max", type=int, default=0, help="Max companies to scrape")
    p_ght.set_defaults(func=cmd_scrape_github_trending)

    # enrich
    p_enrich = subparsers.add_parser("enrich", help="Enrich company data from websites")
    p_enrich.set_defaults(func=cmd_enrich)

    # find-emails
    p_find = subparsers.add_parser("find-emails", help="Discover email addresses")
    p_find.set_defaults(func=cmd_find_emails)

    p_find_founder = subparsers.add_parser("find-founder-emails", help="Find founder/team emails for a company")
    p_find_founder.add_argument("--company", type=str, default="", help="Company name in database")
    p_find_founder.add_argument("--domain", type=str, default="", help="Company domain (e.g. supabase.com)")
    p_find_founder.add_argument("--save", action="store_true", help="Save found contacts into database")
    p_find_founder.set_defaults(func=cmd_find_founder_emails)

    # generate
    p_gen = subparsers.add_parser("generate", help="Generate personalized emails via LLM")
    p_gen.add_argument("--max", type=int, default=0, help="Cap on emails to generate this run (0 = unlimited)")
    p_gen.set_defaults(func=cmd_generate)

    # send
    p_send = subparsers.add_parser("send", help="Send pending emails")
    p_send.add_argument("--dry-run", action="store_true", help="Preview without sending")
    p_send.set_defaults(func=cmd_send)

    # track
    p_track = subparsers.add_parser("track", help="Check inbox for replies")
    p_track.set_defaults(func=cmd_track)

    # stats
    p_stats = subparsers.add_parser("stats", help="Show outreach statistics")
    p_stats.set_defaults(func=cmd_stats)

    # run
    p_run = subparsers.add_parser("run", help="Run the full outreach pipeline")
    p_run.add_argument("--dry-run", action="store_true", help="Preview emails without sending")
    p_run.add_argument("--batch", type=str, default="", help="YC batch filter (e.g. S2024, W2025)")
    p_run.set_defaults(func=cmd_run)

    # follow-up
    p_fu = subparsers.add_parser("follow-up", help="Generate and send follow-up emails")
    p_fu.add_argument("--dry-run", action="store_true", help="Preview without sending")
    p_fu.add_argument("--no-send", action="store_true", help="Generate only, don't send")
    p_fu.set_defaults(func=cmd_followup)

    # dashboard
    p_dash = subparsers.add_parser("dashboard", help="Launch Streamlit dashboard")
    p_dash.set_defaults(func=cmd_dashboard)

    # tracking
    p_track_server = subparsers.add_parser("tracking-server", help="Start email tracking server")
    p_track_server.add_argument("--port", type=int, default=8321, help="Server port")
    p_track_server.set_defaults(func=cmd_tracking)

    p_reset = subparsers.add_parser("reset", help="Reset outreach tables")
    p_reset.add_argument("--stage", choices=["emails", "contacts", "companies", "all"], required=True)
    p_reset.add_argument("--confirm", action="store_true")
    p_reset.set_defaults(func=cmd_reset)

    p_export = subparsers.add_parser("export", help="Export outreach data")
    p_export.add_argument("--format", choices=["csv", "json"], required=True)
    p_export.set_defaults(func=cmd_export)

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        sys.exit(1)

    # Setup logging
    config = load_config()
    setup_logging(config.log_level, config.log_file)

    try:
        args.func(args)
    except KeyboardInterrupt:
        print("\nPipeline interrupted by user. Exiting cleanly.")
        sys.exit(130)


if __name__ == "__main__":
    main()

