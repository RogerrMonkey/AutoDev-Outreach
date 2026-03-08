import unittest
from unittest.mock import patch
import sys

from auto_outreach.outreach import main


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


if __name__ == "__main__":
    unittest.main()
