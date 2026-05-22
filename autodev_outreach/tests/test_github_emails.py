"""Tests for GitHub commit email discovery module."""

import unittest
from unittest.mock import MagicMock, patch

from autodev_outreach.pipeline.github_emails import GitHubEmailFinder


class TestGitHubEmailFinder(unittest.TestCase):

    def setUp(self):
        self.finder = GitHubEmailFinder(token="", user_agent="TestAgent/1.0")

    def test_find_founder_email_no_name(self):
        result = self.finder.find_founder_email("", "example.com")
        self.assertIsNone(result)

    def test_find_founder_email_no_domain(self):
        result = self.finder.find_founder_email("John Doe", "")
        self.assertIsNone(result)

    def test_find_company_emails_empty(self):
        result = self.finder.find_company_emails("", "example.com")
        self.assertEqual(result, [])

    @patch.object(GitHubEmailFinder, "_get_commit_emails")
    @patch.object(GitHubEmailFinder, "_search_user")
    def test_find_founder_email_success(self, mock_search, mock_commits):
        mock_search.return_value = "johndoe"
        mock_commits.return_value = ["john@startup.com", "john@gmail.com"]

        result = self.finder.find_founder_email("John Doe", "startup.com")
        self.assertEqual(result, "john@startup.com")  # Prefers company domain

    @patch.object(GitHubEmailFinder, "_get_commit_emails")
    @patch.object(GitHubEmailFinder, "_search_user")
    def test_find_founder_email_no_domain_match(self, mock_search, mock_commits):
        mock_search.return_value = "johndoe"
        mock_commits.return_value = ["john@gmail.com"]

        result = self.finder.find_founder_email("John Doe", "startup.com")
        self.assertEqual(result, "john@gmail.com")  # Falls back to first

    @patch.object(GitHubEmailFinder, "_search_user")
    def test_find_founder_email_no_user_found(self, mock_search):
        mock_search.return_value = None
        result = self.finder.find_founder_email("John Doe", "startup.com")
        self.assertIsNone(result)

    @patch.object(GitHubEmailFinder, "_get_commit_emails")
    @patch.object(GitHubEmailFinder, "_search_user")
    def test_find_founder_email_no_commits(self, mock_search, mock_commits):
        mock_search.return_value = "johndoe"
        mock_commits.return_value = []

        result = self.finder.find_founder_email("John Doe", "startup.com")
        self.assertIsNone(result)

    @patch.object(GitHubEmailFinder, "_get_org_member_emails")
    @patch.object(GitHubEmailFinder, "_search_org")
    def test_find_company_emails_success(self, mock_search_org, mock_member_emails):
        mock_search_org.return_value = "startupinc"
        mock_member_emails.return_value = ["dev@startup.com", "eng@startup.com"]

        result = self.finder.find_company_emails("Startup Inc", "startup.com")
        self.assertEqual(result, ["dev@startup.com", "eng@startup.com"])

    @patch.object(GitHubEmailFinder, "_search_org")
    def test_find_company_emails_no_org(self, mock_search_org):
        mock_search_org.return_value = None
        result = self.finder.find_company_emails("Unknown Corp", "unknown.com")
        self.assertEqual(result, [])

    def test_noreply_emails_filtered(self):
        """Verify noreply pattern filtering logic."""
        from autodev_outreach.pipeline.github_emails import GITHUB_NOREPLY_PATTERN
        self.assertTrue(GITHUB_NOREPLY_PATTERN.search("user@users.noreply.github.com"))
        self.assertTrue(GITHUB_NOREPLY_PATTERN.search("noreply@example.com"))
        self.assertFalse(GITHUB_NOREPLY_PATTERN.search("john@startup.com"))

    def test_rate_limit_tracking(self):
        """Rate limit tracking is initialized."""
        self.assertEqual(self.finder._remaining_requests, 60)


if __name__ == "__main__":
    unittest.main()

