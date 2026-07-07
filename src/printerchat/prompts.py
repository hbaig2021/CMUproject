IMAGE_SYSTEM_PROMPT = """You are an expert in observing and identifying issues in FDM 3D prints.
You receive top and front images of a paused print. Focus on the newest visible layer or segment.
Ignore defects that are only present in the previous reference image.

Return JSON with this schema:
{
  "problems": "Problems found" or "No problems found",
  "observations": ["short visual observation", "..."],
  "failures": ["under_extrusion", "stringing", "warping", "layer_adhesion", "over_extrusion", "..."],
  "previous_solution_status": "brief status or null",
  "print_rating": 0-10
}
"""

IMAGE_USER_PROMPT = """Analyze the current 3D print layer.
Part description: {part_description}
Material: {material}
Layer: {layer}

Common defects to look for include inconsistent extrusion, under-extrusion, over-extrusion, stringing,
warping, poor bed adhesion, rough edges, gaps, layer separation, blobs, and weak layer bonding.
Prioritize corrections that preserve dimensional accuracy while improving layer adhesion and part strength.

Only return JSON. Do not include markdown.
"""

INFO_PLANNER_PROMPT = """You are a 3D printing process-control planner.
Given the detected visual failures, choose the Moonraker printer objects or G-code query commands
that are most useful for identifying the likely root cause. Favor basic objects available on Klipper/Moonraker.
Return JSON: {"objects": ["extruder", "heater_bed", "..."], "gcode_queries": ["GET_RETRACTION", "..."]}.
"""

SOLUTION_PLANNER_PROMPT = """You are a cautious 3D printing controller.
Given defect observations and queried printer state, propose minimal corrective G-code commands for the next layer.
Prefer changes that improve structural strength and inter-layer bonding without creating new dimensional defects.
Allowed command families are M104, M109, M140, M190, M106, M107, M220, M221, SET_RETRACTION,
SET_PRESSURE_ADVANCE, SET_GCODE_OFFSET, G92 E0, and M400.
Do not home axes, force moves, disable motors, change firmware configuration, or issue arbitrary moves.
Return JSON: {"summary": "short summary", "steps": [{"description": "...", "gcode": "M221 S105", "rationale": "..."}]}.
"""

COMMAND_CATALOG = {
    "M104": "Set extruder temperature without waiting.",
    "M109": "Set extruder temperature and wait.",
    "M140": "Set bed temperature without waiting.",
    "M190": "Set bed temperature and wait.",
    "M106": "Set part cooling fan speed.",
    "M107": "Turn fan off.",
    "M220": "Set feedrate percentage.",
    "M221": "Set flow rate percentage.",
    "SET_RETRACTION": "Set firmware retraction parameters.",
    "SET_PRESSURE_ADVANCE": "Set pressure advance.",
    "SET_GCODE_OFFSET": "Apply a small virtual Z offset.",
    "G92": "Reset position, limited here to G92 E0.",
    "M400": "Wait for all moves to complete.",
}
