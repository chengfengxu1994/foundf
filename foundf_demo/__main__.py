from __future__ import annotations

import argparse
import json
from typing import Sequence

from .core import default_demo_root, healthcheck, initialize_demo, run_demo


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m foundf_demo",
        description="Run FoundF locally with deterministic synthetic data and no API keys.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("init", "Initialize the isolated demo DuckDB warehouse."),
        ("run", "Initialize data, calculate factors and run walk-forward research."),
        ("health", "Validate demo artifacts without modifying them."),
    ):
        command = subparsers.add_parser(name, help=help_text)
        command.add_argument(
            "--root",
            type=str,
            default=None,
            help=f"Demo artifact directory (default: {default_demo_root()})",
        )
    args = parser.parse_args(argv)
    if args.command == "init":
        result = initialize_demo(args.root)
    elif args.command == "run":
        result = run_demo(args.root)
    else:
        result = healthcheck(args.root)
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    return 0 if args.command != "health" or result["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
