import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import requests

from autodev_outreach.core.config import Config
from autodev_outreach.pipeline.generator import EmailGenerator, BANNED_PHRASES, FEW_SHOT_EXAMPLES, FEW_SHOT_EXAMPLE
from autodev_outreach.core.database import OutreachDB

MOCK_OLLAMA_RESPONSE = {
    "response": "Hi,\n\nDevFlow's AI-powered developer productivity platform is tackling a problem I've worked on firsthand â€” I built EduMeet, a full-stack booking system with real-time slot management using React and Node.js. Your platform needs solid frontend engineering and I'd be a strong fit. Resume attached â€” happy to chat if there's a role."
}

MOCK_BANNED_RESPONSE = {
    "response": "Hi,\n\nI came across DevFlow and I'm really impressed by your AI-powered developer productivity platform. I'm reaching out because I'm passionate about this space. I'd love to connect about potential opportunities."
}


class TestEmailGenerator(unittest.TestCase):
    def setUp(self):
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        self.db = OutreachDB(self.db_path)
        self.config = Config()
        self.config.sender_name = "Test User"
        self.config.github_url = "https://github.com/testuser"
        self.config.portfolio_url = "https://testuser.dev"
        self.config.resume_url = "https://testuser.dev/resume"
        self.generator = EmailGenerator(self.config, self.db)

    def tearDown(self):
        self.db.close()
        os.close(self.db_fd)
        try:
            os.unlink(self.db_path)
        except PermissionError:
            pass

    def _create_contact(self):
        """Helper: create a company + contact and return the contact dict."""
        cid = self.db.add_company("DevFlow", "https://devflow.io", "AI dev tools", "SaaS")
        self.db.update_company_enrichment(cid, product_description="AI-powered developer productivity platform")
        self.db.add_contact(cid, "founder@devflow.io", confidence_score=0.9, source="scraped")
        contacts = self.db.get_contacts_without_emails()
        return contacts[0]

    def test_build_prompt(self):
        prompt = self.generator._build_prompt("DevFlow", "AI dev tools", "python, react", "John Smith", True)
        self.assertIn("DevFlow", prompt)
        self.assertIn("AI dev tools", prompt)
        self.assertIn("React", prompt)
        self.assertIn("100 words", prompt)
        self.assertIn("hiring", prompt.lower())
        # Verify few-shot example is included
        self.assertIn("EXAMPLE", prompt)
        # Verify candidate projects are included
        self.assertIn("Example Project", prompt)
        # Verify banned phrase instruction is explicit
        self.assertIn("I came across", prompt)

    def test_build_followup_prompt(self):
        prompt = self.generator._build_followup_prompt("DevFlow", "AI dev tools", 1)
        self.assertIn("DevFlow", prompt)
        self.assertIn("follow-up", prompt.lower())
        self.assertIn("50 words", prompt)
        # Verify banned phrase warnings in followup too
        self.assertIn("circle back", prompt)

    def test_apply_greeting_with_founder(self):
        body = "Hi,\n\nGreat work on your product."
        result = EmailGenerator._apply_greeting(body, "John Smith")
        self.assertIn("Hi John,", result)

    def test_apply_greeting_without_founder(self):
        body = "Hi,\n\nGreat work."
        result = EmailGenerator._apply_greeting(body, "")
        self.assertEqual(result, body)

    def test_find_matching_skills(self):
        matches = self.generator._find_matching_skills("python, javascript, kubernetes")
        self.assertIn("Python", matches)

    @patch("autodev_outreach.pipeline.generator.EmailGenerator._call_llm")
    def test_generate_creates_email(self, mock_llm):
        mock_llm.return_value = MOCK_OLLAMA_RESPONSE["response"]
        contact = self._create_contact()
        result = self.generator.generate(contact)
        self.assertTrue(result)

        pending = self.db.get_pending_emails()
        self.assertEqual(len(pending), 1)
        self.assertIn("Test User", pending[0]["body"])
        self.assertIn("GitHub:", pending[0]["body"])

    @patch("autodev_outreach.pipeline.generator.EmailGenerator._call_llm")
    def test_generate_uses_template_on_llm_failure(self, mock_llm):
        """When LLM returns None, template fallback should generate an email."""
        mock_llm.return_value = None
        contact = self._create_contact()
        result = self.generator.generate(contact)
        # Template fallback should succeed since we have product description
        self.assertTrue(result)

    @patch("autodev_outreach.pipeline.generator.EmailGenerator._call_llm")
    def test_generate_all(self, mock_llm):
        mock_llm.return_value = MOCK_OLLAMA_RESPONSE["response"]
        self._create_contact()
        count = self.generator.generate_all()
        self.assertEqual(count, 1)

    def test_clean_output(self):
        raw = 'Subject: Test\nHere is the email:\nHi,\nGreat work.'
        cleaned = EmailGenerator._clean_output(raw)
        self.assertNotIn("Subject:", cleaned)
        self.assertNotIn("Here is", cleaned)
        self.assertIn("Hi,", cleaned)

    def test_validate_output(self):
        self.assertTrue(EmailGenerator._validate_output("Hi, this is a valid email body with enough words.", "Co"))
        self.assertFalse(EmailGenerator._validate_output("", "Co"))
        self.assertFalse(EmailGenerator._validate_output("short", "Co"))

    def test_append_signature(self):
        body = "Hi, great work on your product."
        self.config.linkedin_url = "https://linkedin.com/in/testuser"
        result = self.generator._append_signature(body)
        self.assertIn("Best,", result)
        self.assertIn("Test User", result)
        self.assertIn("GitHub:", result)
        self.assertIn("Portfolio:", result)
        self.assertIn("Resume:", result)
        self.assertIn("LinkedIn:", result)

    def test_subject_rotation(self):
        subjects = set()
        for _ in range(50):
            subject = self.config.subject_lines[__import__("random").randint(0, len(self.config.subject_lines) - 1)]
            subjects.add(subject)
        # With 50 picks from 4 options, we should see most of them
        self.assertGreater(len(subjects), 1)

    @patch("requests.post")
    def test_call_ollama_connection_error(self, mock_post):
        mock_post.side_effect = requests.ConnectionError("Cannot connect")
        result = self.generator._call_ollama("test prompt")
        self.assertIsNone(result)

    # â”€â”€ New tests for quality improvements â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def test_find_banned_phrases_detects(self):
        body = "Hi, I came across your company and I'm really impressed by what you do."
        found = EmailGenerator._find_banned_phrases(body)
        self.assertIn("i came across", found)
        self.assertIn("really impressed", found)

    def test_find_banned_phrases_clean(self):
        body = "Hi, DevFlow is solving a tough problem with AI-powered testing. I built a React dashboard with real-time updates. Resume attached, happy to chat if there's a fit."
        found = EmailGenerator._find_banned_phrases(body)
        self.assertEqual(found, [])

    @patch("autodev_outreach.pipeline.generator.EmailGenerator._call_llm")
    def test_generate_retries_on_banned_phrases(self, mock_llm):
        """Generate should retry when banned phrases are found, then succeed with clean output."""
        mock_llm.side_effect = [
            MOCK_BANNED_RESPONSE["response"],   # First attempt: has banned phrases
            MOCK_OLLAMA_RESPONSE["response"],    # Second attempt: clean
        ]
        contact = self._create_contact()
        result = self.generator.generate(contact)
        self.assertTrue(result)
        self.assertEqual(mock_llm.call_count, 2)

    @patch("autodev_outreach.pipeline.generator.EmailGenerator._call_llm")
    def test_generate_uses_template_after_max_retries(self, mock_llm):
        """Generate should fallback to template after MAX_RETRIES with bad LLM output."""
        mock_llm.return_value = MOCK_BANNED_RESPONSE["response"]
        contact = self._create_contact()
        result = self.generator.generate(contact)
        # Template fallback should succeed since we have product description
        self.assertTrue(result)
        self.assertEqual(mock_llm.call_count, EmailGenerator.MAX_RETRIES)

    def test_humanize_applies_contractions(self):
        body = "I would like to help. I have built many apps. It is a great product."
        # Run many times â€” at least some contractions should appear
        contracted = False
        for _ in range(20):
            result = EmailGenerator._humanize(body)
            if "I'd" in result or "I've" in result or "it's" in result:
                contracted = True
                break
        self.assertTrue(contracted, "Humanize should apply contractions at least sometimes")

    def test_humanize_preserves_existing_contractions(self):
        body = "I'd like to help. I've built many apps."
        result = EmailGenerator._humanize(body)
        # Should not break already-contracted text
        self.assertIn("I'd", result)
        self.assertIn("I've", result)

    def test_banned_phrases_list_not_empty(self):
        self.assertGreater(len(BANNED_PHRASES), 20)

    def test_few_shot_examples_list(self):
        self.assertEqual(len(FEW_SHOT_EXAMPLES), 3)
        for ex in FEW_SHOT_EXAMPLES:
            self.assertIn("EXAMPLE", ex)
        # Backward-compatible alias
        self.assertEqual(FEW_SHOT_EXAMPLE, FEW_SHOT_EXAMPLES[0])

    def test_prompt_includes_skills_and_projects(self):
        prompt = self.generator._build_prompt("TestCo", "Some product", "react")
        # Skills should be in the prompt
        self.assertIn("Python", prompt)
        # Projects should be in the prompt
        self.assertIn("Example Project", prompt)

    def test_call_llm_routes_to_ollama(self):
        """When provider is 'ollama', _call_llm should call _call_ollama."""
        self.config.llm_provider = "ollama"
        with patch.object(self.generator, "_call_ollama", return_value="test") as mock:
            result = self.generator._call_llm("prompt")
            mock.assert_called_once_with("prompt")
            self.assertEqual(result, "test")

    # â”€â”€ Template fallback tests â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def test_template_fallback_with_product(self):
        """Template should generate a valid email when product info is available."""
        body = self.generator._generate_from_template(
            company_name="TestCorp",
            product="real-time analytics dashboard",
            keywords="react, python, data",
            founder_name="Jane",
            is_hiring=True,
        )
        self.assertIsNotNone(body)
        self.assertIn("Hi,", body)
        # Body should mention the product or company
        self.assertTrue("TestCorp" in body or "analytics dashboard" in body)
        word_count = len(body.split())
        self.assertGreater(word_count, 30)
        self.assertLessEqual(word_count, 150)

    def test_template_fallback_no_data(self):
        """Template returns None when no product or keywords available."""
        body = self.generator._generate_from_template(
            company_name="TestCorp",
            product="",
            keywords="",
            founder_name="",
            is_hiring=False,
        )
        self.assertIsNone(body)

    def test_template_fallback_keywords_only(self):
        """Template works with keywords but no product description."""
        body = self.generator._generate_from_template(
            company_name="TestCorp",
            product="",
            keywords="react, typescript, node.js",
            founder_name="",
            is_hiring=False,
        )
        self.assertIsNotNone(body)
        self.assertIn("Hi,", body)
        # Should use first keyword as product description substitute
        self.assertTrue("react" in body.lower() or "TestCorp" in body)

    def test_truncate_short_text(self):
        """Truncate should not modify short text."""
        result = EmailGenerator._truncate("hello world", 50)
        self.assertEqual(result, "hello world")

    def test_truncate_long_text(self):
        """Truncate should cut at word boundary."""
        text = "this is a long piece of text that needs truncation"
        result = EmailGenerator._truncate(text, 25)
        self.assertTrue(len(result) <= 28)  # max_len + "..."
        self.assertTrue(result.endswith("..."))


if __name__ == "__main__":
    unittest.main()

