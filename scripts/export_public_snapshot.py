"""Export reviewed, tracked files without copying private Git history or pushing."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path, PurePosixPath

from check_public_snapshot import scan_files


def tracked_files(root: Path) -> set[str]:
    return set(subprocess.check_output(
        ["git", "ls-files"], cwd=root, text=True
    ).splitlines())


def manifest_paths(path: Path) -> list[str]:
    return [
        line.strip() for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Private source checkout")
    parser.add_argument("--output", type=Path, required=True, help="New or empty staging directory")
    parser.add_argument("--manifest", type=Path, default=Path("public-sync-allowlist.txt"))
    args = parser.parse_args()
    source = args.source.resolve()
    output = args.output.resolve()
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        parser.error("--output must be a new or empty directory")
    allowed = manifest_paths(args.manifest)
    if len(allowed) != len(set(allowed)):
        parser.error("manifest contains duplicate paths")
    if any(PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts for name in allowed):
        parser.error("manifest contains unsafe paths")
    tracked = tracked_files(source)
    selected = [name for name in allowed if name in tracked]
    findings = scan_files(source, selected)
    if findings:
        print(json.dumps({"status": "BLOCKED", "findings": findings}, indent=2))
        return 1
    output.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    copied = []
    for name in selected:
        content = (source / name).read_bytes()
        digest.update(name.encode("utf-8") + b"\0" + content + b"\0")
        target = output / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        copied.append(name)
    result = {
        "status": "STAGED_NOT_PUSHED",
        "files_copied": len(copied),
        "missing_from_source": sorted(set(allowed) - set(selected)),
        "content_sha256": digest.hexdigest(),
        "history_copied": False,
    }
    (output / "public-export-manifest.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
