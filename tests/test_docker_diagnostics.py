from __future__ import annotations

import json
import subprocess

from scripts.docker_diagnostics import collect


def test_diagnostics_include_permissions_logs_and_redacted_secrets():
    commands = []

    def runner(command):
        commands.append(command)
        stdout = ""
        if command[:2] == ["docker", "inspect"]:
            stdout = json.dumps([{
                "Config": {
                    "User": "1000:1000",
                    "Env": ["PATH=/usr/bin", "SECRET_KEY=not-for-output"],
                },
            }])
        elif command[:2] == ["docker", "logs"]:
            stdout = "API_TOKEN=also-private\nserver started"
        return subprocess.CompletedProcess(command, 0, stdout=stdout, stderr="")

    report = collect("demo", "demo-data", runner=runner)
    assert "not-for-output" not in report
    assert "also-private" not in report
    assert "SECRET_KEY=REDACTED" in report
    assert "API_TOKEN=REDACTED" in report
    assert "Host UID/GID" in report
    assert "docker volume inspect demo-data" in report
    assert "ls -ldn /app/data /app/data/demo" in report
    assert commands[0][:3] == ["docker", "ps", "--all"]
