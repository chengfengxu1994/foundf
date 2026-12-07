"""Emit bounded, secret-redacted diagnostics after a Docker demo failure."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
from typing import Callable

SENSITIVE = re.compile(r"TOKEN|KEY|SECRET|PASSWORD|CREDENTIAL", re.IGNORECASE)
ASSIGNMENT = re.compile(
    r"((?:TOKEN|KEY|SECRET|PASSWORD|CREDENTIAL)[A-Z0-9_]*\s*[=:]\s*)([^\s,;]+)",
    re.IGNORECASE,
)
Runner = Callable[[list[str]], subprocess.CompletedProcess[str]]


def _run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, errors="replace", check=False)


def _redact(text: str) -> str:
    return ASSIGNMENT.sub(r"\1REDACTED", text)


def _redacted_inspect(raw: str) -> str:
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return raw
    for item in payload if isinstance(payload, list) else []:
        config = item.get("Config", {}) if isinstance(item, dict) else {}
        environment = config.get("Env", []) if isinstance(config, dict) else []
        if isinstance(environment, list):
            config["Env"] = [
                f"{entry.split('=', 1)[0]}=REDACTED"
                if "=" in entry and SENSITIVE.search(entry.split("=", 1)[0])
                else entry
                for entry in environment
            ]
    return json.dumps(payload, ensure_ascii=False, indent=2)


def collect(container: str, volume: str, runner: Runner = _run) -> str:
    commands = [
        ["docker", "ps", "--all", "--filter", f"name={container}", "--format", "{{json .}}"],
        ["docker", "inspect", container],
        ["docker", "logs", "--tail", "200", container],
        ["docker", "volume", "inspect", volume],
        ["docker", "exec", container, "id"],
        ["docker", "exec", container, "sh", "-c", "ls -ldn /app/data /app/data/demo"],
    ]
    sections = [f"Host UID/GID: {os.getuid()}/{os.getgid()}" if hasattr(os, "getuid") else "Host UID/GID: unavailable"]
    for command in commands:
        result = runner(command)
        stdout = result.stdout or ""
        if command[:2] == ["docker", "inspect"]:
            stdout = _redacted_inspect(stdout)
        sections.extend([
            f"$ {' '.join(command)}",
            f"exit={result.returncode}",
            _redact(stdout[-30_000:]),
            _redact((result.stderr or "")[-8_000:]),
        ])
    return "\n".join(sections)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--container", default="foundf-ci-demo-api")
    parser.add_argument("--volume", default="foundf-ci-demo")
    parser.add_argument("--output")
    args = parser.parse_args()
    report = collect(args.container, args.volume)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as handle:
            handle.write(report + "\n")
    print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
