from scripts.check_public_snapshot import scan_files


def test_public_policy_accepts_examples_and_reviewed_demo_image(tmp_path):
    (tmp_path / ".env.example").write_text("TUSHARE_TOKEN=\nFOUNDF_ADB_SERIAL=\n", encoding="utf-8")
    docs = tmp_path / "docs" / "assets"
    docs.mkdir(parents=True)
    (docs / "dashboard-demo.png").write_bytes(b"not-a-real-image-for-policy-test")
    (tmp_path / "README.md").write_text(
        "Contact me@example.com. Listen on 127.0.0.1; document 192.0.2.10.\n"
        "export FOUNDF_ADB_SERIAL=your-adb-device-serial\n",
        encoding="utf-8",
    )
    assert scan_files(tmp_path, [".env.example", "README.md", "docs/assets/dashboard-demo.png"]) == []


def test_public_policy_blocks_runtime_secrets_private_addresses_and_devices(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "finance.duckdb").write_bytes(b"blocked")
    private_ip = "192.168" + ".1.20"
    private_path = "/home" + "/private/project"
    email = "person@" + "real-domain.test"
    (tmp_path / "unsafe.md").write_text(
        f"server={private_ip}\npath={private_path}\n"
        f"FOUNDF_ADB_SERIAL=actual-device\n{email}\n",
        encoding="utf-8",
    )
    findings = scan_files(tmp_path, ["data/finance.duckdb", "unsafe.md"])
    kinds = {item["kind"] for item in findings}
    assert kinds >= {"runtime_or_private_path", "private_ipv4", "private_absolute_path", "device_identifier", "non_example_email"}


def test_public_policy_does_not_print_matched_sensitive_values(tmp_path):
    (tmp_path / "unsafe.md").write_text("FOUNDF_ADB_SERIAL=unique-private-value\n", encoding="utf-8")
    findings = scan_files(tmp_path, ["unsafe.md"])
    assert "unique-private-value" not in repr(findings)


def test_public_policy_rejects_unknown_binary_instead_of_skipping(tmp_path):
    (tmp_path / "unexpected.bin").write_bytes(b"\xff\xfe\x00\x80")
    findings = scan_files(tmp_path, ["unexpected.bin"])
    assert findings == [{"file": "unexpected.bin", "kind": "unexpected_binary_file"}]
