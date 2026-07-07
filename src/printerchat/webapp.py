from __future__ import annotations

import argparse
import base64
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import time
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import urlparse

from .agents import PrintSupervisor
from .config import PrinterChatConfig
from .safety import UnsafeCommand, validate_gcode


STATIC_DIR = Path(__file__).resolve().parent / "web"


def public_config(config: PrinterChatConfig) -> Dict[str, Any]:
    data = config.to_dict()
    data["openai_api_key"] = bool(config.openai_api_key)
    return data


def validate_command_list(commands: Iterable[str], config: PrinterChatConfig) -> List[Dict[str, Any]]:
    results = []
    for command in commands:
        try:
            safe = validate_gcode(command, config.limits)
            results.append({"command": command, "ok": True, "normalized": safe.normalized, "error": None})
        except UnsafeCommand as exc:
            results.append({"command": command, "ok": False, "normalized": None, "error": str(exc)})
    return results


def save_data_url(data_url: str, out_dir: Path, name: str) -> Optional[str]:
    if not data_url:
        return None
    if "," not in data_url:
        return None
    header, payload = data_url.split(",", 1)
    extension = "jpg"
    if "image/png" in header:
        extension = "png"
    if "image/webp" in header:
        extension = "webp"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{name}.{extension}"
    path.write_bytes(base64.b64decode(payload))
    return str(path)


class PrinterChatWebHandler(BaseHTTPRequestHandler):
    server_version = "PrinterChatWeb/0.1"

    @property
    def app_config(self) -> PrinterChatConfig:
        return self.server.app_config  # type: ignore[attr-defined]

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self._send_file(STATIC_DIR / "index.html", "text/html; charset=utf-8")
            return
        if parsed.path == "/api/config":
            self._send_json({"config": public_config(self.app_config), "web_serial": True})
            return

        safe_name = parsed.path.strip("/")
        if safe_name in {"app.css", "app.js"}:
            content_type = "text/css; charset=utf-8" if safe_name.endswith(".css") else "application/javascript; charset=utf-8"
            self._send_file(STATIC_DIR / safe_name, content_type)
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        try:
            payload = self._read_json()
            if parsed.path == "/api/simulate":
                self._handle_simulate(payload)
                return
            if parsed.path == "/api/analyze":
                self._handle_analyze(payload)
                return
            if parsed.path == "/api/validate":
                self._handle_validate(payload)
                return
        except Exception as exc:  # noqa: BLE001 - endpoint should return JSON errors.
            self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def log_message(self, format: str, *args: Any) -> None:
        print(f"[web] {self.address_string()} - {format % args}")

    def _handle_simulate(self, payload: Dict[str, Any]) -> None:
        scenario = payload.get("scenario", "under_extrusion")
        config = self.app_config.with_overrides(
            dry_run=True,
            auto_resume=False,
            part_description=payload.get("part_description"),
            material=payload.get("material"),
            output_dir="web_runs",
        )
        result = PrintSupervisor(config).run_once(scenario=scenario)
        validated = validate_command_list([step.get("gcode") for step in result.plan.to_dict()["steps"] if step.get("gcode")], config)
        self._send_json({"result": result.to_dict(), "validated_commands": validated})

    def _handle_analyze(self, payload: Dict[str, Any]) -> None:
        stamp = int(time.time())
        out_dir = Path("web_runs") / f"upload_{stamp}"
        top_image = save_data_url(payload.get("top_image", ""), out_dir, "top")
        front_image = save_data_url(payload.get("front_image", ""), out_dir, "front")
        previous_image = save_data_url(payload.get("previous_image", ""), out_dir, "previous")

        config = self.app_config.with_overrides(
            dry_run=True,
            auto_resume=False,
            part_description=payload.get("part_description"),
            material=payload.get("material"),
            output_dir=str(out_dir),
        )
        scenario = payload.get("scenario")
        result = PrintSupervisor(config).run_once(
            top_image=top_image,
            front_image=front_image,
            previous_image=previous_image,
            scenario=scenario or None,
        )
        validated = validate_command_list([step.get("gcode") for step in result.plan.to_dict()["steps"] if step.get("gcode")], config)
        self._send_json({"result": result.to_dict(), "validated_commands": validated})

    def _handle_validate(self, payload: Dict[str, Any]) -> None:
        commands = payload.get("commands", [])
        if isinstance(commands, str):
            commands = [line.strip() for line in commands.splitlines() if line.strip()]
        self._send_json({"validated_commands": validate_command_list(commands, self.app_config)})

    def _read_json(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        body = self.rfile.read(length).decode("utf-8")
        return json.loads(body)

    def _send_json(self, data: Dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        payload = json.dumps(data, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _send_file(self, path: Path, content_type: str) -> None:
        if not path.exists():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        payload = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def run_server(host: str = "127.0.0.1", port: int = 8765, config_path: Optional[str] = None) -> None:
    config = PrinterChatConfig.load(config_path).with_overrides(dry_run=True, output_dir="web_runs")
    server = ThreadingHTTPServer((host, port), PrinterChatWebHandler)
    server.app_config = config  # type: ignore[attr-defined]
    print(f"PrinterChat web app listening on http://{host}:{port}")
    print("Use Chrome or Edge for USB serial support.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main(argv: Optional[List[str]] = None) -> None:
    parser = argparse.ArgumentParser(description="Launch PrinterChat web app")
    parser.add_argument("--config", help="Path to JSON config file.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    run_server(args.host, args.port, args.config)


if __name__ == "__main__":
    main()
