import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from printerchat.config import PrinterChatConfig


TEST_RUNS = Path(__file__).resolve().parents[1] / "test_runs"


class ConfigTests(unittest.TestCase):
    def test_loads_limits_from_json(self):
        path = TEST_RUNS / "config" / "config.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"limits": {"max_nozzle_temp_c": 210}, "dry_run": True}), encoding="utf-8")
        config = PrinterChatConfig.from_file(str(path))
        self.assertEqual(config.limits.max_nozzle_temp_c, 210)
        self.assertTrue(config.dry_run)


if __name__ == "__main__":
    unittest.main()
