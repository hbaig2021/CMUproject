from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from printerchat.config import SafetyLimits
from printerchat.safety import UnsafeCommand, validate_gcode


class SafetyTests(unittest.TestCase):
    def setUp(self):
        self.limits = SafetyLimits()

    def test_allows_bounded_flow_change(self):
        command = validate_gcode("M221 S105 ; increase flow", self.limits)
        self.assertEqual(command.normalized, "M221 S105")

    def test_rejects_unsafe_temperature(self):
        with self.assertRaises(UnsafeCommand):
            validate_gcode("M104 S260", self.limits)

    def test_rejects_homing(self):
        with self.assertRaises(UnsafeCommand):
            validate_gcode("G28", self.limits)

    def test_bounds_z_adjustment(self):
        with self.assertRaises(UnsafeCommand):
            validate_gcode("SET_GCODE_OFFSET Z_ADJUST=0.2 MOVE=1", self.limits)

    def test_allows_safe_retraction(self):
        command = validate_gcode("SET_RETRACTION RETRACT_LENGTH=2 RETRACT_SPEED=40", self.limits)
        self.assertEqual(command.normalized, "SET_RETRACTION RETRACT_LENGTH=2 RETRACT_SPEED=40")

    def test_allows_prusa_status_queries(self):
        self.assertEqual(validate_gcode("M105", self.limits).normalized, "M105")
        self.assertEqual(validate_gcode("M114", self.limits).normalized, "M114")
        self.assertEqual(validate_gcode("M27", self.limits).normalized, "M27")

    def test_bounds_temperature_autoreport(self):
        self.assertEqual(validate_gcode("M155 S2", self.limits).normalized, "M155 S2")
        with self.assertRaises(UnsafeCommand):
            validate_gcode("M155 S90", self.limits)


if __name__ == "__main__":
    unittest.main()
