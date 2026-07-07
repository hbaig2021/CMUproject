from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from printerchat.agents import PrintSupervisor
from printerchat.config import PrinterChatConfig


TEST_RUNS = Path(__file__).resolve().parents[1] / "test_runs"


class SupervisorTests(unittest.TestCase):
    def test_dry_run_under_extrusion_produces_safe_commands(self):
        out_dir = TEST_RUNS / "under_extrusion"
        out_dir.mkdir(parents=True, exist_ok=True)
        config = PrinterChatConfig(output_dir=str(out_dir), dry_run=True, auto_resume=False)
        result = PrintSupervisor(config).run_once(scenario="under_extrusion")
        commands = [record.command for record in result.execution if record.ok]
        self.assertIn("M221 S105", commands)
        self.assertIn("M220 S90", commands)
        self.assertTrue((out_dir / "layer_3_run.json").exists())

    def test_no_problem_has_no_commands(self):
        out_dir = TEST_RUNS / "none"
        out_dir.mkdir(parents=True, exist_ok=True)
        config = PrinterChatConfig(output_dir=str(out_dir), dry_run=True, auto_resume=False)
        result = PrintSupervisor(config).run_once(scenario="none")
        self.assertFalse(result.detection.problems_found)
        self.assertEqual(result.execution, [])


if __name__ == "__main__":
    unittest.main()
