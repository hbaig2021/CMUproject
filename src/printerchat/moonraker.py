from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterable, Optional
from urllib.parse import urlencode, urljoin
import urllib.error
import urllib.request


class MoonrakerError(RuntimeError):
    pass


class MoonrakerClient:
    def __init__(self, base_url: str, dry_run: bool = True, timeout_seconds: float = 10.0) -> None:
        self.base_url = base_url.rstrip("/") + "/"
        self.dry_run = dry_run
        self.timeout_seconds = timeout_seconds
        self.executed_commands = []

    def get_print_stats(self) -> Dict[str, Any]:
        if self.dry_run:
            return {
                "result": {
                    "status": {
                        "print_stats": {
                            "state": "paused",
                            "filename": "dry_run.gcode",
                            "info": {"current_layer": 3, "total_layer": 12},
                        }
                    }
                }
            }
        return self._request("GET", "printer/objects/query?print_stats")

    def query_objects(self, objects: Iterable[str]) -> Dict[str, Any]:
        unique = [item for item in dict.fromkeys(objects) if item]
        if self.dry_run:
            return self._dry_objects(unique)
        query = "&".join(unique)
        return self._request("GET", f"printer/objects/query?{query}")

    def run_gcode_script(self, command: str) -> Dict[str, Any]:
        self.executed_commands.append(command)
        if self.dry_run:
            return {"dry_run": True, "script": command}
        return self._request("POST", "printer/gcode/script", {"script": command})

    def query_gcode_store(self, count: int = 1) -> Dict[str, Any]:
        if self.dry_run:
            return {"dry_run": True, "responses": []}
        return self._request("GET", f"server/gcode_store?{urlencode({'count': count})}")

    def resume_print(self) -> Dict[str, Any]:
        if self.dry_run:
            return {"dry_run": True, "resumed": True}
        return self._request("POST", "printer/print/resume", {})

    def capture_snapshot(self, camera_url: str, output_path: str) -> str:
        if self.dry_run:
            raise MoonrakerError("Cannot capture camera snapshots in dry-run mode.")
        url = camera_url if camera_url.startswith("http") else urljoin(self.base_url, camera_url)
        request = urllib.request.Request(url, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                payload = response.read()
        except urllib.error.URLError as exc:
            raise MoonrakerError(f"Snapshot request failed: {exc}") from exc
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, "wb") as handle:
            handle.write(payload)
        return output_path

    def _request(self, method: str, path: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        url = urljoin(self.base_url, path)
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                body = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise MoonrakerError(f"Moonraker HTTP error {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise MoonrakerError(f"Moonraker request failed: {exc}") from exc
        return json.loads(body) if body else {}

    @staticmethod
    def _dry_objects(objects: Iterable[str]) -> Dict[str, Any]:
        status: Dict[str, Any] = {}
        for name in objects:
            if name == "extruder":
                status[name] = {
                    "temperature": 200.0,
                    "target": 200.0,
                    "power": 0.35,
                    "can_extrude": True,
                    "pressure_advance": 0.0,
                }
            elif name == "heater_bed":
                status[name] = {"temperature": 60.0, "target": 60.0, "power": 0.22}
            elif name == "gcode_move":
                status[name] = {
                    "speed_factor": 1.0,
                    "speed": 50.0,
                    "extrude_factor": 1.0,
                    "position": [100.0, 100.0, 1.2, 45.0],
                    "gcode_position": [100.0, 100.0, 1.2, 45.0],
                }
            elif name == "print_stats":
                status[name] = {
                    "state": "paused",
                    "filename": "dry_run.gcode",
                    "filament_used": 420.0,
                    "info": {"current_layer": 3, "total_layer": 12},
                }
            elif name == "fan":
                status[name] = {"speed": 0.4, "rpm": None}
            elif name == "firmware_retraction":
                status[name] = {
                    "retract_length": 0.8,
                    "retract_speed": 30.0,
                    "unretract_extra_length": 0.0,
                    "unretract_speed": 30.0,
                }
            else:
                status[name] = {"available": True}
        return {"result": {"status": status}}

