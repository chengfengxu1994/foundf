"""Record reproducible build evidence without publishing a release."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPOSITORY = "https://github.com/chengfengxu1994/foundf"


def _artifact(path: Path, root: Path) -> dict:
    return {
        "path": path.resolve().relative_to(root.resolve()).as_posix(),
        "bytes": path.stat().st_size,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


def generate(root: Path, dist: Path, coverage: Path, sbom: Path, output: Path) -> dict:
    wheel = sorted(dist.glob("*.whl"))
    sdist = sorted(dist.glob("*.tar.gz"))
    if len(wheel) != 1 or len(sdist) != 1:
        raise ValueError("exactly one wheel and one sdist are required")
    export_verification = root / "audit/public_export_verification.json"
    if not coverage.is_file() or not sbom.is_file() or not export_verification.is_file():
        raise ValueError("coverage, SBOM, and public-export evidence are required")
    export_data = json.loads(export_verification.read_text(encoding="utf-8"))
    if export_data.get("status") != "PASS":
        raise ValueError("public-export verification must pass before provenance generation")
    coverage_data = json.loads(coverage.read_text(encoding="utf-8"))
    status = subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True, check=True).stdout
    report = {
        "schema_version": "foundf.release_provenance.v1",
        "status": "GENERATED_NOT_RELEASED",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "repository": REPOSITORY,
        "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
        "worktree_clean": not bool(status.strip()),
        "source_worktree_clean_before_generation": os.getenv("FOUNDF_SOURCE_WORKTREE_CLEAN") == "true",
        "license": "Apache-2.0",
        "build": {
            "python": sys.version,
            "platform": platform.platform(),
            "command": "python -m build --wheel --sdist",
            "isolation": True,
        },
        "coverage": {"totals": coverage_data["totals"], "artifact": _artifact(coverage, root)},
        "sbom": _artifact(sbom, root),
        "public_export": _artifact(export_verification, root),
        "benchmark_artifacts": [
            _artifact(path, root) for path in sorted((root / "audit").glob("benchmark_*.json"))
        ],
        "artifacts": [_artifact(wheel[0], root), _artifact(sdist[0], root)],
        "ci_run_url": os.getenv("FOUNDF_CI_RUN_URL"),
        "signature": {"signed": False, "note": "Evidence manifest only; not a signature or release approval."},
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--dist", type=Path, default=Path("dist"))
    parser.add_argument("--coverage", type=Path, default=Path("coverage.json"))
    parser.add_argument("--sbom", type=Path, default=Path("audit/sbom.cyclonedx.json"))
    parser.add_argument("--output", type=Path, default=Path("audit/release_provenance.json"))
    args = parser.parse_args()
    root = args.root.resolve()
    dist = args.dist if args.dist.is_absolute() else root / args.dist
    coverage = args.coverage if args.coverage.is_absolute() else root / args.coverage
    sbom = args.sbom if args.sbom.is_absolute() else root / args.sbom
    output = args.output if args.output.is_absolute() else root / args.output
    report = generate(root, dist, coverage, sbom, output)
    print(json.dumps({"output": str(output), "status": report["status"], "commit": report["commit"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
