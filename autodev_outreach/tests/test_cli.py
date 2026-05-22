import unittest
from pathlib import Path
from unittest.mock import patch

from autodev_outreach.cli import main, _export_rows


class TestCLI(unittest.TestCase):
    def test_no_command_shows_help(self):
        with patch("sys.argv", ["outreach"]):
            with self.assertRaises(SystemExit) as ctx:
                main()
            self.assertEqual(ctx.exception.code, 1)

    def test_stats_command_parses(self):
        """Test that stats command runs without crashing (creates a fresh db)."""
        with patch("sys.argv", ["outreach", "stats"]):
            # This will create outreach.db and print stats (all zeros)
            try:
                main()
            except SystemExit:
                pass  # OK if it exits cleanly

    def test_help_flag(self):
        with patch("sys.argv", ["outreach", "--help"]):
            with self.assertRaises(SystemExit) as ctx:
                main()
            self.assertEqual(ctx.exception.code, 0)

    def test_export_csv(self):
        rows = [{
            "email_id": 1,
            "status": "sent",
            "send_attempts": 1,
            "subject": "Hi",
            "body": "Body",
            "created_at": "2026-01-01 00:00:00",
            "sent_at": "2026-01-01 00:01:00",
            "contact_email": "a@example.com",
            "role": "",
            "source": "scraped",
            "company_name": "ACME",
            "company_website": "https://acme.com",
        }]
        path = _export_rows("csv", rows)
        try:
            content = Path(path).read_text(encoding="utf-8")
            self.assertIn("email_id,status,send_attempts", content)
            self.assertIn("ACME", content)
        finally:
            if path.exists():
                path.unlink()


if __name__ == "__main__":
    unittest.main()

