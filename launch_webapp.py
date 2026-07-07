from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from printerchat.webapp import run_server  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Launch the PrinterChat web app")
    parser.add_argument("--config")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    run_server(host=args.host, port=args.port, config_path=args.config)


if __name__ == "__main__":
    main()
