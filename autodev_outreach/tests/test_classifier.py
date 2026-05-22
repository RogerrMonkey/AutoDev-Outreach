"""Tests for the reply classifier module."""

import unittest

from autodev_outreach.pipeline.classifier import classify_reply, classify_to_status


class TestClassifyReply(unittest.TestCase):
    """Test keyword-based reply classification."""

    # â”€â”€ Positive (interview) signals â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def test_interview_invitation(self):
        result = classify_reply(
            "Re: Developer interested in your startup",
            "Thanks for reaching out! We'd love to schedule an interview. Please book a time on our Calendly."
        )
        self.assertEqual(result, "positive")

    def test_lets_chat(self):
        result = classify_reply("Re: Hello", "Sounds great, let's chat next week. Are you available Tuesday?")
        self.assertEqual(result, "positive")

    def test_coding_challenge(self):
        result = classify_reply("Next Steps", "We'd like to send you a coding challenge as the next step.")
        self.assertEqual(result, "positive")

    def test_technical_screen(self):
        result = classify_reply("Re: Interest", "We'd like to schedule a technical screen with our team.")
        self.assertEqual(result, "positive")

    def test_interested_in_you(self):
        result = classify_reply("Re: Application", "We're interested in your background. Can we set up a call?")
        self.assertEqual(result, "positive")

    def test_phone_screen(self):
        result = classify_reply("Phone Screen", "We'd like to set up a phone screen. Please book a slot.")
        self.assertEqual(result, "positive")

    # â”€â”€ Rejection signals â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def test_not_a_fit(self):
        result = classify_reply("Re: Interest", "Thanks for reaching out, but we're not a fit at this time.")
        self.assertEqual(result, "rejection")

    def test_no_openings(self):
        result = classify_reply("Re: Developer", "We don't have any open positions right now.")
        self.assertEqual(result, "rejection")

    def test_moved_forward_with_another(self):
        result = classify_reply("Update", "We've moved forward with another candidate. Best of luck!")
        self.assertEqual(result, "rejection")

    def test_unfortunately(self):
        result = classify_reply("Re: Application", "Unfortunately, we are not hiring at the moment.")
        self.assertEqual(result, "rejection")

    def test_position_filled(self):
        result = classify_reply("Re: Role", "The position has been filled. Thank you for your interest.")
        self.assertEqual(result, "rejection")

    def test_hiring_freeze(self):
        result = classify_reply("Re: Interest", "We're currently in a hiring freeze and won't be proceeding.")
        self.assertEqual(result, "rejection")

    def test_do_not_contact(self):
        result = classify_reply("Re: Outreach", "Please do not contact us again.")
        self.assertEqual(result, "rejection")

    # â”€â”€ Neutral signals â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

    def test_out_of_office(self):
        result = classify_reply("Out of Office", "I'm currently out of office and will return Monday.")
        self.assertEqual(result, "neutral")

    def test_auto_reply(self):
        result = classify_reply("Automatic Reply", "This is an automatic reply. I will get back to you soon.")
        self.assertEqual(result, "neutral")

    def test_on_vacation(self):
        result = classify_reply("OOO", "I'm on vacation until Jan 15. Will respond later.")
        self.assertEqual(result, "neutral")

    def test_acknowledgment(self):
        result = classify_reply("Re: Hello", "Thank you for your email. We received your message.")
        self.assertEqual(result, "neutral")

    def test_keep_on_file(self):
        result = classify_reply("Re: Application", "We'll keep your resume on file for future openings.")
        self.assertEqual(result, "neutral")

    def test_ambiguous_defaults_neutral(self):
        result = classify_reply("Re: Hi", "OK")
        self.assertEqual(result, "neutral")

    def test_empty_body(self):
        result = classify_reply("", "")
        self.assertEqual(result, "neutral")


class TestClassifyToStatus(unittest.TestCase):
    """Test status mapping from classification."""

    def test_positive_maps_to_interview(self):
        status = classify_to_status("Re: Hi", "Let's schedule an interview next week.")
        self.assertEqual(status, "interview")

    def test_rejection_maps_to_rejected(self):
        status = classify_to_status("Re: Hi", "Unfortunately we're not hiring.")
        self.assertEqual(status, "rejected")

    def test_neutral_maps_to_replied(self):
        status = classify_to_status("Re: Hi", "Thanks, I'm out of office.")
        self.assertEqual(status, "replied")


if __name__ == "__main__":
    unittest.main()

