from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Optional

from .agents import PrintSupervisor
from .config import PrinterChatConfig


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="PrinterChat / LLM-3D Print recreation")
    parser.add_argument("--config", help="Path to JSON config file.")
    sub = parser.add_subparsers(dest="command", required=True)

    simulate = sub.add_parser("simulate", help="Run a dry scenario without printer hardware.")
    simulate.add_argument("--scenario", default="under_extrusion", choices=["under_extrusion", "stringing", "warping", "over_extrusion", "none"])
    simulate.add_argument("--part", default=None, help="Part description override.")
    simulate.add_argument("--out", default=None, help="Output directory override.")

    analyze = sub.add_parser("analyze", help="Analyze saved top/front camera images.")
    analyze.add_argument("--top", required=False, help="Top camera image.")
    analyze.add_argument("--front", required=False, help="Front camera image.")
    analyze.add_argument("--previous", help="Previous combined/reference image.")
    analyze.add_argument("--part", default=None, help="Part description override.")
    analyze.add_argument("--dry-run", action="store_true", help="Do not contact the printer.")

    run = sub.add_parser("run", help="Run against a Moonraker printer.")
    run.add_argument("--once", action="store_true", help="Run a single cycle.")
    run.add_argument("--dry-run", action="store_true", help="Plan without executing printer commands.")
    run.add_argument("--auto-resume", action="store_true", help="Resume print after successful command execution.")

    web = sub.add_parser("web", help="Launch the local web app.")
    web.add_argument("--host", default="127.0.0.1", help="Host interface.")
    web.add_argument("--port", default=8765, type=int, help="HTTP port.")

    return parser


def main(argv: Optional[list[str]] = None) -> None:
    args = build_parser().parse_args(argv)
    config = PrinterChatConfig.load(args.config)

    if args.command == "simulate":
        config = config.with_overrides(
            dry_run=True,
            auto_resume=False,
            part_description=args.part,
            output_dir=args.out,
        )
        result = PrintSupervisor(config).run_once(scenario=args.scenario)
        print(result.to_json())
        return

    if args.command == "analyze":
        config = config.with_overrides(dry_run=args.dry_run or config.dry_run, part_description=args.part)
        result = PrintSupervisor(config).run_once(
            top_image=args.top,
            front_image=args.front,
            previous_image=args.previous,
        )
        print(result.to_json())
        return

    if args.command == "run":
        config = config.with_overrides(
            dry_run=True if args.dry_run else config.dry_run,
            auto_resume=True if args.auto_resume else config.auto_resume,
        )
        supervisor = PrintSupervisor(config)
        while True:
            result = supervisor.run_once()
            print(result.to_json())
            if args.once:
                return
            time.sleep(config.poll_interval_seconds)

    if args.command == "web":
        from .webapp import run_server

        run_server(host=args.host, port=args.port, config_path=args.config)
        return

    raise SystemExit(f"Unknown command: {args.command}")


if __name__ == "__main__":
    main(sys.argv[1:])
