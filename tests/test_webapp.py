from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from printerchat.config import PrinterChatConfig
from printerchat.webapp import public_config, validate_command_list


class WebAppTests(unittest.TestCase):
    def test_public_config_hides_key(self):
        config = PrinterChatConfig(openai_api_key="sk-test")
        self.assertIs(public_config(config)["openai_api_key"], True)

    def test_validate_command_list(self):
        config = PrinterChatConfig()
        results = validate_command_list(["M105", "G28"], config)
        self.assertTrue(results[0]["ok"])
        self.assertFalse(results[1]["ok"])


if __name__ == "__main__":
    unittest.main()
