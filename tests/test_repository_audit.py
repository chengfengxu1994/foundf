from __future__ import annotations

import json
import subprocess

from scripts.audit_repository import STATUSES, audit_tree
from scripts.audit_repository import main as audit_main


def test_audit_tree_detects_cycles_coverage_and_source_metrics(tmp_path):
    (tmp_path / "a.py").write_text(
        "import b\nVALUE = {'mutable': 1}\n\ndef public(x):\n    return x + 1\n",
        encoding="utf-8",
    )
    (tmp_path / "b.py").write_text("import a\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "a.py", "b.py"], cwd=tmp_path, check=True)
    subprocess.run([
        "git", "-c", "user.name=Test", "-c", "user.email=test@example.com",
        "commit", "-qm", "fixture",
    ], cwd=tmp_path, check=True)
    coverage = {
        "files": {
            "a.py": {"summary": {
                "covered_lines": 5, "num_statements": 10,
                "percent_covered": 50,
            }}
        }
    }
    report = audit_tree(tmp_path, coverage)
    assert report["schema_version"] == "foundf.repository_audit.v1"
    assert report["repository"]["candidate_files"] == 2
    assert report["import_cycles"] == [["a.py", "b.py"]]
    first = report["files"][0]
    assert first["file_path"] == "a.py"
    assert first["public_api"][0]["name"] == "public"
    assert first["verification_status"] == "VERIFIED"
    assert first["test_coverage"]["percent_covered"] == 50
    assert first["source_metrics"]["numeric_literals"] >= 2
    assert first["dependencies"]["internal"] == ["b"]
    assert report["files"][1]["verification_status"] == "UNVERIFIED"
    assert set(STATUSES) == {"CHECKED", "VERIFIED", "UNVERIFIED", "NOT_APPLICABLE"}
    json.dumps(report)
    output = tmp_path / "audit-result.json"
    assert audit_main([
        "--root", str(tmp_path), "--fail-on-cycles", "--output", str(output),
    ]) == 1
    assert json.loads(output.read_text(encoding="utf-8"))["import_cycles"] == [["a.py", "b.py"]]


def test_audit_excludes_generated_audit_outputs(tmp_path):
    (tmp_path / "module.py").write_text("VALUE = 1\n", encoding="utf-8")
    (tmp_path / "audit").mkdir()
    (tmp_path / "audit" / "repository_audit.json").write_text("{}", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    report = audit_tree(tmp_path)
    assert [entry["file_path"] for entry in report["files"]] == ["module.py"]
