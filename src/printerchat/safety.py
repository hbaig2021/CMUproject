from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Optional

from .config import SafetyLimits


class UnsafeCommand(ValueError):
    pass


@dataclass
class ValidatedCommand:
    original: str
    normalized: str


def strip_comment(command: str) -> str:
    return command.split(";", 1)[0].strip()


def validate_gcode(command: str, limits: SafetyLimits) -> ValidatedCommand:
    raw = command.strip()
    normalized = strip_comment(raw)
    if not normalized:
        raise UnsafeCommand("Empty G-code command.")

    head = normalized.split()[0].upper()
    if head in {"M104", "M109"}:
        temp = _required_s_value(normalized)
        _range(temp, limits.min_nozzle_temp_c, limits.max_nozzle_temp_c, "nozzle temperature")
        return ValidatedCommand(raw, f"{head} S{_format_number(temp)}")
    if head in {"M140", "M190"}:
        temp = _required_s_value(normalized)
        _range(temp, limits.min_bed_temp_c, limits.max_bed_temp_c, "bed temperature")
        return ValidatedCommand(raw, f"{head} S{_format_number(temp)}")
    if head == "M106":
        speed = _optional_s_value(normalized, default=255.0)
        _range(speed, 0, 255, "fan speed")
        return ValidatedCommand(raw, f"M106 S{int(round(speed))}")
    if head == "M107":
        return ValidatedCommand(raw, "M107")
    if head == "M220":
        pct = _required_s_value(normalized)
        _range(pct, limits.min_speed_factor_pct, limits.max_speed_factor_pct, "speed factor")
        return ValidatedCommand(raw, f"M220 S{int(round(pct))}")
    if head == "M221":
        pct = _required_s_value(normalized)
        _range(pct, limits.min_flow_factor_pct, limits.max_flow_factor_pct, "flow factor")
        return ValidatedCommand(raw, f"M221 S{int(round(pct))}")
    if head == "SET_RETRACTION":
        return ValidatedCommand(raw, _validate_set_retraction(normalized, limits))
    if head == "SET_PRESSURE_ADVANCE":
        advance = _required_named_float(normalized, "ADVANCE")
        _range(advance, 0, limits.max_pressure_advance, "pressure advance")
        return ValidatedCommand(raw, f"SET_PRESSURE_ADVANCE ADVANCE={_format_number(advance)}")
    if head == "SET_GCODE_OFFSET":
        adjust = _required_named_float(normalized, "Z_ADJUST")
        _range(abs(adjust), 0, limits.max_z_adjust_mm, "absolute Z adjustment")
        move = _optional_named_float(normalized, "MOVE", 1.0)
        if move not in (0, 1, 0.0, 1.0):
            raise UnsafeCommand("SET_GCODE_OFFSET MOVE must be 0 or 1.")
        return ValidatedCommand(raw, f"SET_GCODE_OFFSET Z_ADJUST={_format_number(adjust)} MOVE={int(move)}")
    if head in {"M105", "M114", "M115", "M24", "M25", "M27"}:
        return ValidatedCommand(raw, head)
    if head == "M155":
        seconds = _required_s_value(normalized)
        _range(seconds, 0, 30, "temperature autoreport interval")
        return ValidatedCommand(raw, f"M155 S{int(round(seconds))}")
    if head == "G92" and normalized.upper() == "G92 E0":
        return ValidatedCommand(raw, "G92 E0")
    if head == "M400":
        return ValidatedCommand(raw, "M400")

    raise UnsafeCommand(f"Command is not in the allowed autonomous subset: {head}")


def _validate_set_retraction(command: str, limits: SafetyLimits) -> str:
    length = _optional_named_float(command, "RETRACT_LENGTH", None)
    speed = _optional_named_float(command, "RETRACT_SPEED", None)
    extra = _optional_named_float(command, "UNRETRACT_EXTRA_LENGTH", None)
    unretract_speed = _optional_named_float(command, "UNRETRACT_SPEED", None)
    parts = ["SET_RETRACTION"]
    if length is not None:
        _range(length, 0, limits.max_retract_length_mm, "retract length")
        parts.append(f"RETRACT_LENGTH={_format_number(length)}")
    if speed is not None:
        _range(speed, 1, limits.max_retract_speed_mms, "retract speed")
        parts.append(f"RETRACT_SPEED={_format_number(speed)}")
    if extra is not None:
        _range(extra, 0, limits.max_retract_length_mm, "unretract extra length")
        parts.append(f"UNRETRACT_EXTRA_LENGTH={_format_number(extra)}")
    if unretract_speed is not None:
        _range(unretract_speed, 1, limits.max_retract_speed_mms, "unretract speed")
        parts.append(f"UNRETRACT_SPEED={_format_number(unretract_speed)}")
    if len(parts) == 1:
        raise UnsafeCommand("SET_RETRACTION needs at least one bounded parameter.")
    return " ".join(parts)


def _required_s_value(command: str) -> float:
    value = _optional_s_value(command, None)
    if value is None:
        raise UnsafeCommand(f"{command.split()[0]} requires an S value.")
    return value


def _optional_s_value(command: str, default: Optional[float]) -> Optional[float]:
    match = re.search(r"(?:^|\s)S(-?\d+(?:\.\d+)?)", command, re.IGNORECASE)
    return float(match.group(1)) if match else default


def _required_named_float(command: str, name: str) -> float:
    value = _optional_named_float(command, name, None)
    if value is None:
        raise UnsafeCommand(f"{command.split()[0]} requires {name}.")
    return value


def _optional_named_float(command: str, name: str, default: Optional[float]) -> Optional[float]:
    match = re.search(rf"(?:^|\s){re.escape(name)}=(-?\d+(?:\.\d+)?)", command, re.IGNORECASE)
    return float(match.group(1)) if match else default


def _range(value: float, low: float, high: float, label: str) -> None:
    if value < low or value > high:
        raise UnsafeCommand(f"{label} {value} is outside allowed range [{low}, {high}].")


def _format_number(value: float) -> str:
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.4f}".rstrip("0").rstrip(".")
