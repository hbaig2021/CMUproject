from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
from typing import Any, Dict, Optional


@dataclass
class SafetyLimits:
    max_nozzle_temp_c: float = 205.0
    min_nozzle_temp_c: float = 170.0
    max_bed_temp_c: float = 70.0
    min_bed_temp_c: float = 0.0
    min_speed_factor_pct: int = 50
    max_speed_factor_pct: int = 120
    min_flow_factor_pct: int = 85
    max_flow_factor_pct: int = 120
    max_z_adjust_mm: float = 0.05
    max_pressure_advance: float = 1.0
    max_retract_length_mm: float = 6.0
    max_retract_speed_mms: float = 80.0

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "SafetyLimits":
        data = data or {}
        fields = cls.__dataclass_fields__
        values = {key: data[key] for key in fields if key in data}
        return cls(**values)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "max_nozzle_temp_c": self.max_nozzle_temp_c,
            "min_nozzle_temp_c": self.min_nozzle_temp_c,
            "max_bed_temp_c": self.max_bed_temp_c,
            "min_bed_temp_c": self.min_bed_temp_c,
            "min_speed_factor_pct": self.min_speed_factor_pct,
            "max_speed_factor_pct": self.max_speed_factor_pct,
            "min_flow_factor_pct": self.min_flow_factor_pct,
            "max_flow_factor_pct": self.max_flow_factor_pct,
            "max_z_adjust_mm": self.max_z_adjust_mm,
            "max_pressure_advance": self.max_pressure_advance,
            "max_retract_length_mm": self.max_retract_length_mm,
            "max_retract_speed_mms": self.max_retract_speed_mms,
        }


@dataclass
class PrinterChatConfig:
    printer_url: str = "http://127.0.0.1"
    front_camera_url: str = "http://127.0.0.1/webcam3/?action=snapshot"
    top_camera_url: str = "http://127.0.0.1/webcam/?action=snapshot"
    part_description: str = "raised CMU letters"
    material: str = "PLA"
    printer_model: str = "Klipper/Moonraker FDM printer"
    model: str = "gpt-4o"
    poll_interval_seconds: int = 20
    output_dir: str = "runs"
    dry_run: bool = True
    auto_resume: bool = False
    openai_api_key: Optional[str] = None
    request_timeout_seconds: float = 20.0
    limits: SafetyLimits = field(default_factory=SafetyLimits)

    @classmethod
    def from_file(cls, path: str) -> "PrinterChatConfig":
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return cls.from_dict(data)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PrinterChatConfig":
        values = dict(data)
        values["limits"] = SafetyLimits.from_dict(values.get("limits"))
        if not values.get("openai_api_key"):
            values["openai_api_key"] = os.environ.get("OPENAI_API_KEY")
        return cls(**{key: value for key, value in values.items() if key in cls.__dataclass_fields__})

    @classmethod
    def load(cls, path: Optional[str] = None) -> "PrinterChatConfig":
        config_path = path or os.environ.get("PRINTERCHAT_CONFIG")
        if config_path and Path(config_path).exists():
            return cls.from_file(config_path)
        config = cls(openai_api_key=os.environ.get("OPENAI_API_KEY"))
        return config

    def with_overrides(self, **overrides: Any) -> "PrinterChatConfig":
        data = self.to_dict()
        data.update({key: value for key, value in overrides.items() if value is not None})
        return self.from_dict(data)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "printer_url": self.printer_url,
            "front_camera_url": self.front_camera_url,
            "top_camera_url": self.top_camera_url,
            "part_description": self.part_description,
            "material": self.material,
            "printer_model": self.printer_model,
            "model": self.model,
            "poll_interval_seconds": self.poll_interval_seconds,
            "output_dir": self.output_dir,
            "dry_run": self.dry_run,
            "auto_resume": self.auto_resume,
            "openai_api_key": self.openai_api_key,
            "request_timeout_seconds": self.request_timeout_seconds,
            "limits": self.limits.to_dict(),
        }

