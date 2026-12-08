"""Fail-closed policy checks for files intended for the public repository."""

from __future__ import annotations

import argparse
import ipaddress
import json
import re
import subprocess
from pathlib import Path, PurePosixPath

FORBIDDEN_PREFIXES = ("data/", "reports/", ".secrets/", ".agent-artifacts/", "history/")
FORBIDDEN_SUFFIXES = {
    ".db", ".sqlite", ".sqlite3", ".duckdb", ".parquet", ".log", ".apk", ".aab",
    ".pem", ".p12", ".pfx", ".key", ".zip", ".gz", ".tar", ".whl",
    ".exe", ".dll", ".so", ".dylib", ".pickle", ".pkl", ".npz", ".npy",
}
PRIVATE_ABSOLUTE_PATH = re.compile(r"(?<![\w])/(?:srv|home|Users|root)/[^\s`\"']+")
WINDOWS_PROFILE_PATH = re.compile(r"(?i)\b[A-Z]:\\(?:Users|ProgramData)\\[^\s`\"']+")
ULA_IPV6 = re.compile(r"(?i)(?<![0-9a-f:])(?:fc|fd)[0-9a-f]{2}(?::[0-9a-f]*)+(?![0-9a-f:])")
EMAIL = re.compile(r"(?i)\b[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}\b")
IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
PRIVATE_KEY = re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")
DEVICE_ASSIGNMENT = re.compile(r"(?im)^\s*(?:export\s+)?FOUNDF_ADB_SERIAL\s*=\s*(\S+)")


def _is_documentation_address(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    return (
        address.is_loopback
        or address.is_unspecified
        or value.startswith(("192.0.2.", "198.51.100.", "203.0.113."))
    )


def scan_files(root: Path, files: list[str]) -> list[dict[str, object]]:
    findings: list[dict[str, object]] = []
    for name in sorted(files):
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts:
            findings.append({"file": name, "kind": "unsafe_path"})
            continue
        if name.startswith(FORBIDDEN_PREFIXES):
            findings.append({"file": name, "kind": "runtime_or_private_path"})
            continue
        if path.suffix.lower() in FORBIDDEN_SUFFIXES:
            findings.append({"file": name, "kind": "binary_or_credential_suffix"})
            continue
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp"}:
            if not name.startswith("docs/assets/") or "demo" not in path.stem:
                findings.append({"file": name, "kind": "unreviewed_image"})
            continue
        source = root / path
        if source.is_symlink():
            findings.append({"file": name, "kind": "symlink_not_allowed"})
            continue
        if not source.is_file():
            findings.append({"file": name, "kind": "missing_file"})
            continue
        if source.stat().st_size > 5_000_000:
            findings.append({"file": name, "kind": "file_too_large"})
            continue
        try:
            text = source.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            findings.append({"file": name, "kind": "unexpected_binary_file"})
            continue
        for line_number, line in enumerate(text.splitlines(), start=1):
            checks = (
                ("private_absolute_path", PRIVATE_ABSOLUTE_PATH),
                ("windows_profile_path", WINDOWS_PROFILE_PATH),
                ("unique_local_ipv6", ULA_IPV6),
                ("private_key", PRIVATE_KEY),
            )
            for kind, pattern in checks:
                if pattern.search(line):
                    findings.append({"file": name, "line": line_number, "kind": kind})
            for match in IPV4.finditer(line):
                value = match.group(0)
                try:
                    address = ipaddress.ip_address(value)
                except ValueError:
                    continue
                if address.is_private and not _is_documentation_address(value):
                    findings.append({"file": name, "line": line_number, "kind": "private_ipv4"})
            for match in EMAIL.finditer(line):
                if not match.group(0).lower().endswith("@example.com"):
                    findings.append({"file": name, "line": line_number, "kind": "non_example_email"})
            for match in DEVICE_ASSIGNMENT.finditer(line):
                value = match.group(1).strip("'\"")
                if value and not value.startswith("your-"):
                    findings.append({"file": name, "line": line_number, "kind": "device_identifier"})
    return findings


def candidate_files(root: Path) -> list[str]:
    output = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=root,
        text=True,
    )
    return [name for name in output.splitlines() if name]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    root = args.root.resolve()
    files = candidate_files(root)
    findings = scan_files(root, files)
    print(json.dumps({
        "status": "PASS" if not findings else "FAIL",
        "files_scanned": len(files),
        "findings": findings,
    }, indent=2))
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
