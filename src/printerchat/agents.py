from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from .config import PrinterChatConfig
from .image_io import combine_images, encode_image_as_data_url
from .llm import LLMError, OpenAIChatClient
from .models import (
    ControlPlan,
    DetectionResult,
    ExecutionRecord,
    LayerContext,
    PlanStep,
    PrinterSnapshot,
    RunResult,
)
from .moonraker import MoonrakerClient, MoonrakerError
from .prompts import IMAGE_SYSTEM_PROMPT, IMAGE_USER_PROMPT, SOLUTION_PLANNER_PROMPT
from .safety import UnsafeCommand, validate_gcode


class ErrorDetectionAgent:
    def __init__(self, config: PrinterChatConfig, llm: OpenAIChatClient) -> None:
        self.config = config
        self.llm = llm

    def analyze(self, context: LayerContext) -> DetectionResult:
        if context.scenario:
            return heuristic_detection(context.scenario)
        image_path = context.combined_image or context.top_image or context.front_image
        if self.llm.enabled and image_path and Path(image_path).exists():
            content: List[Dict[str, Any]] = [
                {
                    "type": "text",
                    "text": IMAGE_USER_PROMPT.format(
                        part_description=context.part_description,
                        material=context.material,
                        layer=context.layer,
                    ),
                }
            ]
            if context.previous_image and Path(context.previous_image).exists():
                content.append({"type": "text", "text": "Previous reference image:"})
                content.append({"type": "image_url", "image_url": {"url": encode_image_as_data_url(context.previous_image)}})
            content.append({"type": "text", "text": "Current print image:"})
            content.append({"type": "image_url", "image_url": {"url": encode_image_as_data_url(image_path)}})
            response = self.llm.chat(
                [
                    {"role": "system", "content": IMAGE_SYSTEM_PROMPT},
                    {"role": "user", "content": content},
                ]
            )
            return DetectionResult.from_text(response)
        return DetectionResult.no_problem("No API key or image supplied; defaulting to no visible defect.")


class InformationPlannerAgent:
    def plan(self, detection: DetectionResult) -> List[str]:
        if not detection.problems_found:
            return ["print_stats"]
        joined = " ".join(detection.failures + detection.observations).lower()
        objects = ["print_stats", "gcode_move", "extruder"]
        if any(term in joined for term in ["adhesion", "warping", "warp", "lift"]):
            objects.extend(["heater_bed", "fan"])
        if any(term in joined for term in ["stringing", "ooz", "retract"]):
            objects.extend(["firmware_retraction", "fan"])
        if any(term in joined for term in ["under", "extrusion", "gap", "sparse"]):
            objects.extend(["firmware_retraction", "fan"])
        if any(term in joined for term in ["over", "blob", "bulge"]):
            objects.extend(["fan"])
        return list(dict.fromkeys(objects))


class InformationExecutorAgent:
    def __init__(self, printer: MoonrakerClient) -> None:
        self.printer = printer

    def gather(self, objects: List[str]) -> PrinterSnapshot:
        return PrinterSnapshot(objects=self.printer.query_objects(objects))


class SolutionPlannerAgent:
    def __init__(self, config: PrinterChatConfig, llm: OpenAIChatClient) -> None:
        self.config = config
        self.llm = llm

    def plan(self, detection: DetectionResult, snapshot: PrinterSnapshot) -> ControlPlan:
        if not detection.problems_found:
            return ControlPlan([], "No corrective commands needed.")
        if self.llm.enabled:
            try:
                return self._llm_plan(detection, snapshot)
            except (LLMError, ValueError, KeyError, TypeError):
                pass
        return heuristic_solution_plan(detection, snapshot, self.config)

    def _llm_plan(self, detection: DetectionResult, snapshot: PrinterSnapshot) -> ControlPlan:
        response = self.llm.chat(
            [
                {"role": "system", "content": SOLUTION_PLANNER_PROMPT},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "detection": detection.to_dict(),
                            "printer_state": snapshot.to_dict(),
                            "material": self.config.material,
                            "printer_model": self.config.printer_model,
                            "limits": self.config.limits.to_dict(),
                        },
                        indent=2,
                    ),
                },
            ]
        )
        parsed = json.loads(response)
        steps = []
        for item in parsed.get("steps", []):
            command = item.get("gcode")
            if command:
                command = validate_gcode(command, self.config.limits).normalized
            steps.append(
                PlanStep(
                    description=item.get("description", "Corrective action"),
                    gcode=command,
                    rationale=item.get("rationale", ""),
                    requires_human=bool(item.get("requires_human", False)),
                )
            )
        return ControlPlan(steps, parsed.get("summary", "LLM generated corrective plan."))


class SolutionExecutorAgent:
    def __init__(self, config: PrinterChatConfig, printer: MoonrakerClient) -> None:
        self.config = config
        self.printer = printer

    def execute(self, plan: ControlPlan) -> List[ExecutionRecord]:
        records: List[ExecutionRecord] = []
        for command in plan.commands():
            try:
                safe = validate_gcode(command, self.config.limits)
                response = self.printer.run_gcode_script(safe.normalized)
                records.append(ExecutionRecord(safe.normalized, True, response=response))
            except (UnsafeCommand, MoonrakerError) as exc:
                records.append(ExecutionRecord(command, False, error=str(exc)))
        return records


class PrintSupervisor:
    def __init__(self, config: PrinterChatConfig) -> None:
        self.config = config
        self.printer = MoonrakerClient(
            config.printer_url,
            dry_run=config.dry_run,
            timeout_seconds=config.request_timeout_seconds,
        )
        self.llm = OpenAIChatClient(
            config.openai_api_key,
            model=config.model,
            timeout_seconds=config.request_timeout_seconds,
        )
        self.detector = ErrorDetectionAgent(config, self.llm)
        self.info_planner = InformationPlannerAgent()
        self.info_executor = InformationExecutorAgent(self.printer)
        self.solution_planner = SolutionPlannerAgent(config, self.llm)
        self.solution_executor = SolutionExecutorAgent(config, self.printer)

    def run_once(
        self,
        top_image: Optional[str] = None,
        front_image: Optional[str] = None,
        previous_image: Optional[str] = None,
        layer: Optional[int] = None,
        scenario: Optional[str] = None,
    ) -> RunResult:
        out_dir = Path(self.config.output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        if layer is None:
            layer = self._current_layer()

        if not scenario and not top_image and not front_image and not self.config.dry_run:
            top_image = str(out_dir / f"top_layer_{layer}.jpg")
            front_image = str(out_dir / f"front_layer_{layer}.jpg")
            self.printer.capture_snapshot(self.config.top_camera_url, top_image)
            self.printer.capture_snapshot(self.config.front_camera_url, front_image)

        combined = None
        if top_image or front_image:
            combined = combine_images(top_image, front_image, str(out_dir / f"combined_layer_{layer}.jpg"))

        context = LayerContext(
            layer=layer,
            part_description=self.config.part_description,
            material=self.config.material,
            top_image=top_image,
            front_image=front_image,
            combined_image=combined,
            previous_image=previous_image,
            scenario=scenario,
        )

        detection = self.detector.analyze(context)
        information_required = self.info_planner.plan(detection)
        snapshot = self.info_executor.gather(information_required)
        plan = self.solution_planner.plan(detection, snapshot)
        execution = self.solution_executor.execute(plan)
        resumed = False
        if self.config.auto_resume and all(item.ok for item in execution):
            self.printer.resume_print()
            resumed = True

        result = RunResult(context, detection, information_required, snapshot, plan, execution, resumed)
        log_path = out_dir / f"layer_{layer}_run.json"
        log_path.write_text(result.to_json(), encoding="utf-8")
        return result

    def _current_layer(self) -> int:
        try:
            stats = self.printer.get_print_stats()
            info = stats["result"]["status"]["print_stats"].get("info", {})
            return int(info.get("current_layer", 0))
        except (KeyError, TypeError, ValueError, MoonrakerError):
            return 0


def heuristic_detection(scenario: str) -> DetectionResult:
    key = scenario.lower().replace("-", "_").strip()
    if key in {"none", "ok", "clean", "no_problem"}:
        return DetectionResult.no_problem("Heuristic clean scenario.")
    if key in {"under_extrusion", "underextrusion", "gaps"}:
        return DetectionResult(
            True,
            [
                "Extruded roads look sparse and discontinuous.",
                "Visible gaps appear between adjacent toolpaths.",
                "Edges are weak and not fully bonded.",
            ],
            ["under_extrusion", "poor_layer_adhesion"],
            3.0,
            None,
            "Heuristic under-extrusion scenario.",
        )
    if key in {"stringing", "oozing"}:
        return DetectionResult(
            True,
            ["Thin strands appear between travel moves.", "Small blobs appear at path starts and stops."],
            ["stringing", "oozing"],
            5.0,
            None,
            "Heuristic stringing scenario.",
        )
    if key in {"warping", "bed_adhesion", "lifting"}:
        return DetectionResult(
            True,
            ["A corner is lifting from the build surface.", "The lower layer is curling upward."],
            ["warping", "poor_bed_adhesion"],
            4.0,
            None,
            "Heuristic warping scenario.",
        )
    if key in {"over_extrusion", "blobs"}:
        return DetectionResult(
            True,
            ["Toolpaths look swollen.", "Excess material creates ridges and local blobs."],
            ["over_extrusion", "blobs"],
            5.0,
            None,
            "Heuristic over-extrusion scenario.",
        )
    return DetectionResult.no_problem(f"Unknown scenario '{scenario}', defaulting to clean.")


def heuristic_solution_plan(
    detection: DetectionResult,
    snapshot: PrinterSnapshot,
    config: PrinterChatConfig,
) -> ControlPlan:
    joined = " ".join(detection.failures + detection.observations).lower()
    failure_text = " ".join(detection.failures).lower()
    steps: List[PlanStep] = []

    if any(term in joined for term in ["under", "gap", "sparse"]):
        flow = _current_factor(snapshot, "extrude_factor", 100) + 5
        flow = min(flow, config.limits.max_flow_factor_pct)
        steps.append(
            PlanStep(
                "Increase extrusion flow slightly.",
                f"M221 S{int(flow)}",
                "Under-extrusion and gaps usually improve with a small flow increase.",
            )
        )
        steps.append(
            PlanStep(
                "Slow the next layer.",
                "M220 S90",
                "Lower speed gives the filament more time to bond.",
            )
        )
        target = _target_temperature(snapshot, "extruder", 200) + 5
        target = min(target, config.limits.max_nozzle_temp_c)
        steps.append(
            PlanStep(
                "Raise nozzle temperature within the configured limit.",
                f"M104 S{int(target)}",
                "A small temperature increase can improve flow and layer bonding.",
            )
        )

    if any(term in joined for term in ["string", "ooz"]):
        target = max(_target_temperature(snapshot, "extruder", 200) - 5, config.limits.min_nozzle_temp_c)
        steps.append(
            PlanStep(
                "Lower nozzle temperature slightly.",
                f"M104 S{int(target)}",
                "Stringing often improves when melt viscosity increases slightly.",
            )
        )
        retract_length = min(2.0, config.limits.max_retract_length_mm)
        retract_speed = min(40.0, config.limits.max_retract_speed_mms)
        steps.append(
            PlanStep(
                "Increase firmware retraction conservatively.",
                f"SET_RETRACTION RETRACT_LENGTH={retract_length} RETRACT_SPEED={retract_speed}",
                "More retraction can reduce oozing during travel moves.",
            )
        )

    if any(term in failure_text for term in ["warp", "bed_adhesion"]) or any(term in joined for term in ["corner is lifting", "build surface", "bed adhesion"]):
        bed = min(_target_temperature(snapshot, "heater_bed", 60) + 5, config.limits.max_bed_temp_c)
        steps.append(
            PlanStep(
                "Increase bed temperature within limit.",
                f"M140 S{int(bed)}",
                "Bed adhesion and corner lifting often improve with a warmer build surface.",
            )
        )
        steps.append(
            PlanStep(
                "Reduce speed for the next layer.",
                "M220 S85",
                "A slower layer reduces pulling forces on weakly adhered regions.",
            )
        )

    if any(term in failure_text for term in ["over", "blob"]):
        flow = max(_current_factor(snapshot, "extrude_factor", 100) - 5, config.limits.min_flow_factor_pct)
        steps.append(
            PlanStep(
                "Reduce extrusion flow slightly.",
                f"M221 S{int(flow)}",
                "Over-extrusion and blobs usually improve with a small flow reduction.",
            )
        )
        steps.append(
            PlanStep(
                "Enable strong part cooling.",
                "M106 S220",
                "Cooling can help excess material set before it smears.",
            )
        )

    if steps:
        steps.append(PlanStep("Reset extruder position bookkeeping.", "G92 E0", "Keeps later extrusion moves consistent."))
        steps.append(PlanStep("Wait for queued motion to settle.", "M400", "Keeps command handoff deterministic."))
    return ControlPlan(steps, "Heuristic corrective plan generated from detected failure modes.")


def _status_object(snapshot: PrinterSnapshot, name: str) -> Dict[str, Any]:
    return snapshot.objects.get("result", {}).get("status", {}).get(name, {})


def _target_temperature(snapshot: PrinterSnapshot, name: str, default: float) -> float:
    obj = _status_object(snapshot, name)
    value = obj.get("target") or obj.get("temperature") or default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _current_factor(snapshot: PrinterSnapshot, key: str, default_pct: int) -> int:
    obj = _status_object(snapshot, "gcode_move")
    value = obj.get(key)
    try:
        if value is None:
            return default_pct
        return int(round(float(value) * 100))
    except (TypeError, ValueError):
        return default_pct
