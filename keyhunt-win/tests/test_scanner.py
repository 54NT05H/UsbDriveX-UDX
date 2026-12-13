"""Tests for keyhunt.core.scanner using harmless generated files only."""

import hashlib
import os
import threading
from pathlib import Path

from keyhunt.core.config import resource_path
from keyhunt.core.logger import EventLogger
from keyhunt.core.scanner import DriveScanner


def test_scanner_verdicts_size_limit_and_symlinks(tmp_path: Path) -> None:
    scan_dir = tmp_path / "usb_sim"
    scan_dir.mkdir()

    clean_file = scan_dir / "notes.txt"
    clean_file.write_text("hello student project", encoding="utf-8")

    matched_file = scan_dir / "test_marker.txt"
    matched_file.write_text("benign KEYHUNT_TEST_SIGNATURE_MARKER data", encoding="utf-8")

    risky_file = scan_dir / "setup.bat"
    risky_file.write_text("@echo off\necho hello\n", encoding="utf-8")

    large_file = scan_dir / "big.bin"
    large_file.write_bytes(b"0" * (2 * 1024 * 1024))  # 2 MB > 1 MB limit in test

    blocklist_file = tmp_path / "blocklist.txt"
    blocked_target = scan_dir / "blocked.txt"
    blocked_target.write_text("known hash test", encoding="utf-8")
    digest = hashlib.sha256(blocked_target.read_bytes()).hexdigest()
    blocklist_file.write_text(f"{digest}\n", encoding="utf-8")

    # Optional symlink test (may require Developer Mode on Windows; skip symlink creation if denied)
    symlink_created = False
    outside = tmp_path / "outside.txt"
    outside.write_text("KEYHUNT_TEST_SIGNATURE_MARKER", encoding="utf-8")
    link_path = scan_dir / "link.txt"
    try:
        os.symlink(outside, link_path)
        symlink_created = True
    except OSError:
        symlink_created = False

    logger = EventLogger(tmp_path / "events.jsonl")
    scanner = DriveScanner(
        rules_path=resource_path("rules/default_rules.json"),
        blocklist_path=blocklist_file,
        max_file_mb=1,
        logger=logger,
    )
    summary = scanner.scan_directory(scan_dir)
    by_name = {Path(r.path).name: r for r in summary.results}

    assert by_name["notes.txt"].verdict == "CLEAN"
    assert by_name["test_marker.txt"].verdict == "MATCHED"
    assert "KeyHunt-Harmless-Test-Marker" in by_name["test_marker.txt"].matched_rules
    assert by_name["blocked.txt"].verdict == "MATCHED"
    assert "SHA256-Blocklist" in by_name["blocked.txt"].matched_rules
    assert by_name["setup.bat"].verdict == "SUSPICIOUS"
    assert by_name["setup.bat"].risky_extension is True
    assert by_name["big.bin"].verdict == "SKIPPED"
    if symlink_created:
        assert "link.txt" not in by_name


def test_scanner_cancellation(tmp_path: Path) -> None:
    scan_dir = tmp_path / "cancel_sim"
    scan_dir.mkdir()
    for i in range(10):
        (scan_dir / f"f{i}.txt").write_text("clean", encoding="utf-8")

    scanner = DriveScanner(
        rules_path=resource_path("rules/default_rules.json"),
        blocklist_path=resource_path("rules/hash_blocklist.txt"),
    )
    cancel = threading.Event()
    cancel.set()
    summary = scanner.scan_directory(scan_dir, cancel_event=cancel)
    assert summary.cancelled is True
    assert len(summary.results) == 0
