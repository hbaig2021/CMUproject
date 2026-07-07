from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import re
from typing import Any, Dict, Iterable, List, Optional


def _clean_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    text = str(value).strip()
    if not text:
        return []
    lines = [line.strip(" -\t") for line in text.splitlines()]
    return [line for line in lines if line]


def _rating_from_any(value: Any) -> Optional[float]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = re.search(r"(\d+(?:\.\d+)?)", str(value))
    return float(match.group(1)) if match else None


@dataclass
class DetectionResult:
    problems_found: bool
    observations: List[str] = field(default_factory=list)
    failures: List[str] = field(default_factory=list)
    print_rating: Optional[float] = None
    previous_solution_status: Optional[str] = None
    raw: str = ""

    @classmethod
    def no_problem(cls, raw: str = "") -> "DetectionResult":
        return cls(False, ["No visible defect detected."], [], 10.0, None, raw)

    @classmethod
    def from_text(cls, text: str) -> "DetectionResult":
        """Parse either JSON or the loose key/value format used in the paper repo."""
        raw = text or ""
        parsed: Dict[str, Any] = {}
        try:
            loaded = json.loads(raw)
            if isinstance(loaded, dict):
                parsed = loaded
        except json.JSONDecodeError:
            parsed = cls._parse_loose_format(raw)

        problems_value = str(
            parsed.get("problems")
            or parsed.get("Problems")
            or parsed.get("problems_found")
            or ""
        ).lower()
        failures = _clean_list(parsed.get("failures") or parsed.get("Failure"))
        observations = _clean_list(parsed.get("observations") or parsed.get("Observations"))
        rating = _rating_from_any(parsed.get("print_rating") or parsed.get("Print_Rating"))
        previous = parsed.get("previous_solution_status") or parsed.get("Previous solution status")

        found = bool(failures)
        if "no problem" in problems_value or "no visible" in problems_value:
            found = False
        elif "problem" in problems_value or "failure" in problems_value:
            found = True

        return cls(found, observations, failures, rating, previous, raw)

    @staticmethod
    def _parse_loose_format(text: str) -> Dict[str, Any]:
        result: Dict[str, Any] = {}
        current_key: Optional[str] = None
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            match = re.match(r'"?([A-Za-z_ ]+)"?\s*:\s*(.*)', stripped)
            if match:
                current_key = match.group(1).strip()
                result[current_key] = match.group(2).strip().strip('"')
                continue
            if current_key:
                result[current_key] = f"{result[current_key]}\n{stripped}".strip()
        return result

    def to_dict(self) -> Dict[str, Any]:
        return {
            "problems_found": self.problems_found,
            "observations": self.observations,
            "failures": self.failures,
            "print_rating": self.print_rating,
            "previous_solution_status": self.previous_solution_status,
            "raw": self.raw,
        }


@dataclass
class PrinterSnapshot:
    objects: Dict[str, Any] = field(default_factory=dict)
    gcode_responses: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {"objects": self.objects, "gcode_responses": self.gcode_responses}


@dataclass
class PlanStep:
    description: str
    gcode: Optional[str] = None
    rationale: str = ""
    requires_human: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "description": self.description,
            "gcode": self.gcode,
            "rationale": self.rationale,
            "requires_human": self.requires_human,
        }


@dataclass
class ControlPlan:
    steps: List[PlanStep] = field(default_factory=list)
    summary: str = ""

    def commands(self) -> Iterable[str]:
        for step in self.steps:
            if step.gcode:
                yield step.gcode

    def to_dict(self) -> Dict[str, Any]:
        return {"summary": self.summary, "steps": [step.to_dict() for step in self.steps]}


@dataclass
class LayerContext:
    layer: int
    part_description: str
    material: str
    top_image: Optional[str] = None
    front_image: Optional[str] = None
    combined_image: Optional[str] = None
    previous_image: Optional[str] = None
    scenario: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "layer": self.layer,
            "part_description": self.part_description,
            "material": self.material,
            "top_image": self.top_image,
            "front_image": self.front_image,
            "combined_image": self.combined_image,
            "previous_image": self.previous_image,
            "scenario": self.scenario,
        }


@dataclass
class ExecutionRecord:
    command: str
    ok: bool
    response: Any = None
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "command": self.command,
            "ok": self.ok,
            "response": self.response,
            "error": self.error,
        }


@dataclass
class RunResult:
    context: LayerContext
    detection: DetectionResult
    information_required: List[str]
    snapshot: PrinterSnapshot
    plan: ControlPlan
    execution: List[ExecutionRecord]
    resumed: bool
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return {
            "created_at": self.created_at,
            "context": self.context.to_dict(),
            "detection": self.detection.to_dict(),
            "information_required": self.information_required,
            "snapshot": self.snapshot.to_dict(),
            "plan": self.plan.to_dict(),
            "execution": [item.to_dict() for item in self.execution],
            "resumed": self.resumed,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, sort_keys=True)

