"""Verify required release files, allowlist completeness, and content hashes."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

try:
    from scripts.check_public_snapshot import scan_files
except ImportError:  # Direct script execution keeps the scripts directory on sys.path.
    from check_public_snapshot import scan_files

REQUIRED_FILES = (
    "LICENSE", "NOTICE", "README.md", "README_zh-CN.md", "CONTRIBUTING.md",
    "SECURITY.md", "pyproject.toml", "requirements.txt", "requirements-lock.txt",
    "docker-compose.yml", "compose.demo.yaml", "deploy/dashboard/Dockerfile",
    "deploy/dashboard/requirements.txt", "deploy/runtime/Dockerfile",
    "foundf_demo/core.py", "foundf_demo/synthetic.py", "api/main.py",
    "api/static/demo.html", ".github/workflows/ci.yml", ".github/workflows/security.yml",
    ".github/workflows/codeql.yml", "foundf/metrics.py", "foundf/validation.py",
    "benchmarks/run_benchmark.py", "benchmarks/external_engines.py",
    "benchmarks/constraints.txt", "audit/repository_audit.json",
    "audit/NUMERICAL_CORRECTNESS.md", "audit/sbom.cyclonedx.json",
)


def verify_export(root: Path, manifest: Path, required: tuple[str, ...] = REQUIRED_FILES) -> dict:
    root = root.resolve()
    candidates = sorted(set(subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=root, text=True,
    ).splitlines()))
    allowed = sorted(set(
        line.strip() for line in manifest.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ))
    missing = [name for name in allowed if not (root / name).is_file() or (root / name).is_symlink()]
    unexpected = [name for name in candidates if name not in allowed]
    required_missing = [name for name in required if name not in allowed or not (root / name).is_file()]
    policy_findings = scan_files(root, candidates)
    hashes = {
        name: hashlib.sha256((root / name).read_bytes()).hexdigest()
        for name in allowed
        if name != "audit/public_export_verification.json"
        and (root / name).is_file() and not (root / name).is_symlink()
    }
    return {
        "schema_version": "foundf.public_export_verification.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "PASS" if not any((missing, unexpected, required_missing, policy_findings)) else "FAIL",
        "allowlisted_files": len(allowed),
        "candidate_files": len(candidates),
        "missing_allowlisted_files": missing,
        "unexpected_files": unexpected,
        "required_files_missing": required_missing,
        "policy_findings": policy_findings,
        "hash_exclusions": ["audit/public_export_verification.json"],
        "sha256": hashes,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--manifest", type=Path, default=Path("public-sync-allowlist.txt"))
    parser.add_argument("--output", type=Path, default=Path("audit/public_export_verification.json"))
    args = parser.parse_args()
    root = args.root.resolve()
    manifest = args.manifest if args.manifest.is_absolute() else root / args.manifest
    report = verify_export(root, manifest)
    output = args.output if args.output.is_absolute() else root / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "sha256"}, indent=2))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
