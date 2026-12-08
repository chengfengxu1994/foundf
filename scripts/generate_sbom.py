"""Generate a CycloneDX SBOM from the audited runtime lockfile."""

from __future__ import annotations

import argparse
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path


def generate(lockfile: Path) -> dict:
    components = []
    for raw in lockfile.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "==" not in line:
            raise ValueError(f"unlocked dependency entry: {line}")
        name, version = line.split("==", 1)
        if not name or not version:
            raise ValueError(f"invalid dependency entry: {line}")
        purl = f"pkg:pypi/{name.lower().replace('_', '-')}@{version}"
        components.append({
            "type": "library",
            "bom-ref": purl,
            "name": name,
            "version": version,
            "purl": purl,
        })
    if not components:
        raise ValueError("lockfile has no dependencies")
    components.sort(key=lambda item: item["name"].lower())
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "tools": [{"name": "foundf-generate-sbom", "version": "1"}],
            "component": {"type": "application", "name": "foundf"},
        },
        "components": components,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lockfile", type=Path, default=Path("requirements-lock.txt"))
    parser.add_argument("--output", type=Path, default=Path("audit/sbom.cyclonedx.json"))
    args = parser.parse_args()
    report = generate(args.lockfile)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output), "components": len(report["components"])}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
