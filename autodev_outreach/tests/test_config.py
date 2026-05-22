import unittest

from autodev_outreach.core.config import Config


class TestConfig(unittest.TestCase):
    def test_config_validation_bad_port(self):
        cfg = Config()
        cfg.smtp_port = "587"  # type: ignore[assignment]
        with self.assertRaises(AssertionError):
            cfg.validate()


if __name__ == "__main__":
    unittest.main()
