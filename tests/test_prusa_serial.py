from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from printerchat.prusa_serial import parse_position_line, parse_sd_status_line, parse_temperature_line


class PrusaSerialTests(unittest.TestCase):
    def test_parse_temperature_line(self):
        report = parse_temperature_line("ok T:203.4 /205.0 B:59.8 /60.0 @:42 B@:12")
        self.assertEqual(report.hotend_c, 203.4)
        self.assertEqual(report.hotend_target_c, 205.0)
        self.assertEqual(report.bed_c, 59.8)
        self.assertEqual(report.bed_target_c, 60.0)

    def test_parse_position_line(self):
        report = parse_position_line("X:10.00 Y:22.50 Z:0.28 E:4.20 Count X:1000")
        self.assertEqual(report.x, 10.0)
        self.assertEqual(report.y, 22.5)
        self.assertEqual(report.z, 0.28)
        self.assertEqual(report.e, 4.2)

    def test_parse_sd_status_line(self):
        report = parse_sd_status_line("SD printing byte 25/100")
        self.assertTrue(report.printing)
        self.assertEqual(report.percent, 25.0)
        self.assertFalse(parse_sd_status_line("Not SD printing").printing)


if __name__ == "__main__":
    unittest.main()
