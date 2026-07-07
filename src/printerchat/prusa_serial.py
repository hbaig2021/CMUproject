from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Dict, Optional


@dataclass
class TemperatureReport:
    hotend_c: Optional[float] = None
    hotend_target_c: Optional[float] = None
    bed_c: Optional[float] = None
    bed_target_c: Optional[float] = None

    def to_dict(self) -> Dict[str, Optional[float]]:
        return {
            "hotend_c": self.hotend_c,
            "hotend_target_c": self.hotend_target_c,
            "bed_c": self.bed_c,
            "bed_target_c": self.bed_target_c,
        }


@dataclass
class PositionReport:
    x: Optional[float] = None
    y: Optional[float] = None
    z: Optional[float] = None
    e: Optional[float] = None

    def to_dict(self) -> Dict[str, Optional[float]]:
        return {"x": self.x, "y": self.y, "z": self.z, "e": self.e}


@dataclass
class SdStatusReport:
    printing: Optional[bool] = None
    current_byte: Optional[int] = None
    total_byte: Optional[int] = None
    percent: Optional[float] = None

    def to_dict(self) -> Dict[str, Optional[float]]:
        return {
            "printing": self.printing,
            "current_byte": self.current_byte,
            "total_byte": self.total_byte,
            "percent": self.percent,
        }


def parse_temperature_line(line: str) -> TemperatureReport:
    """Parse common Prusa/Marlin M105 responses."""
    report = TemperatureReport()
    hotend = re.search(r"(?:^|\s)T:([-+]?\d+(?:\.\d+)?)\s*/\s*([-+]?\d+(?:\.\d+)?)", line)
    bed = re.search(r"(?:^|\s)B:([-+]?\d+(?:\.\d+)?)\s*/\s*([-+]?\d+(?:\.\d+)?)", line)
    if hotend:
        report.hotend_c = float(hotend.group(1))
        report.hotend_target_c = float(hotend.group(2))
    if bed:
        report.bed_c = float(bed.group(1))
        report.bed_target_c = float(bed.group(2))
    return report


def parse_position_line(line: str) -> PositionReport:
    """Parse common Prusa/Marlin M114 responses."""
    report = PositionReport()
    for axis in ("X", "Y", "Z", "E"):
        match = re.search(rf"(?:^|\s){axis}:([-+]?\d+(?:\.\d+)?)", line, re.IGNORECASE)
        if match:
            setattr(report, axis.lower(), float(match.group(1)))
    return report


def parse_sd_status_line(line: str) -> SdStatusReport:
    """Parse common M27 responses such as 'SD printing byte 123/456'."""
    normalized = line.strip()
    if "Not SD printing" in normalized:
        return SdStatusReport(printing=False)
    match = re.search(r"SD printing byte\s+(\d+)\s*/\s*(\d+)", normalized, re.IGNORECASE)
    if not match:
        return SdStatusReport()
    current = int(match.group(1))
    total = int(match.group(2))
    percent = (current / total * 100.0) if total else None
    return SdStatusReport(True, current, total, percent)

