from __future__ import annotations

import hashlib
import json
import subprocess

import pytest

from scripts.generate_sbom import generate
from scripts.release_provenance import generate as generate_provenance
from scripts.verify_public_export import verify_export


def test_sbom_contains_sorted_purls_and_rejects_unlocked_entries(tmp_path):
    lockfile = tmp_path / "requirements.txt"
    lockfile.write_text("zeta==1.0\nalpha==2.0\n", encoding="utf-8")
    report = generate(lockfile)
    assert report["bomFormat"] == "CycloneDX"
    assert [item["name"] for item in report["components"]] == ["alpha", "zeta"]
    assert report["components"][0]["purl"] == "pkg:pypi/alpha@2.0"
    lockfile.write_text("alpha\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unlocked"):
        generate(lockfile)


def test_public_export_verifier_fails_for_missing_required_files(tmp_path):
    (tmp_path / "README.md").write_text("demo", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "README.md"], cwd=tmp_path, check=True)
    manifest = tmp_path / "public-sync-allowlist.txt"
    manifest.write_text("README.md\npublic-sync-allowlist.txt\n", encoding="utf-8")
    assert verify_export(tmp_path, manifest, required=("README.md",))["status"] == "PASS"
    (tmp_path / "README.md").unlink()
    report = verify_export(tmp_path, manifest, required=("README.md",))
    assert report["status"] == "FAIL"
    assert report["required_files_missing"] == ["README.md"]


def test_release_provenance_hashes_actual_artifacts(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "--allow-empty", "-qm", "fixture"], cwd=tmp_path, check=True)
    dist = tmp_path / "dist"
    dist.mkdir()
    wheel = dist / "foundf-test.whl"
    wheel.write_bytes(b"wheel")
    archive = dist / "foundf-test.tar.gz"
    archive.write_bytes(b"sdist")
    coverage = tmp_path / "coverage.json"
    coverage.write_text(json.dumps({"totals": {"percent_covered": 50}}), encoding="utf-8")
    sbom = tmp_path / "sbom.json"
    sbom.write_text("{}", encoding="utf-8")
    audit = tmp_path / "audit"
    audit.mkdir()
    (audit / "public_export_verification.json").write_text(
        json.dumps({"status": "PASS"}), encoding="utf-8",
    )
    output = tmp_path / "provenance.json"
    report = generate_provenance(tmp_path, dist, coverage, sbom, output)
    assert report["status"] == "GENERATED_NOT_RELEASED"
    assert report["worktree_clean"] is False
    assert report["source_worktree_clean_before_generation"] is False
    assert report["artifacts"][0]["path"] == "dist/foundf-test.whl"
    assert str(tmp_path) not in json.dumps(report)
    assert report["artifacts"][0]["sha256"] == hashlib.sha256(b"wheel").hexdigest()
    assert report["sbom"]["sha256"] == hashlib.sha256(b"{}").hexdigest()
    assert report["coverage"]["artifact"]["sha256"] == hashlib.sha256(coverage.read_bytes()).hexdigest()
    assert output.is_file()
    (audit / "public_export_verification.json").write_text(
        json.dumps({"status": "FAIL"}), encoding="utf-8",
    )
    with pytest.raises(ValueError, match="must pass"):
        generate_provenance(tmp_path, dist, coverage, sbom, output)


def test_export_report_does_not_claim_its_own_changing_hash(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    report_path = tmp_path / "audit/public_export_verification.json"
    report_path.parent.mkdir()
    report_path.write_text("{}", encoding="utf-8")
    manifest = tmp_path / "public-sync-allowlist.txt"
    manifest.write_text(
        "public-sync-allowlist.txt\naudit/public_export_verification.json\n",
        encoding="utf-8",
    )
    report = verify_export(tmp_path, manifest, required=())
    assert report["status"] == "PASS"
    assert "audit/public_export_verification.json" not in report["sha256"]
