"""Tests for keyhunt.logger."""

import json
import os
import stat
from pathlib import Path

import pytest

from keyhunt.logger import EventLogger


def test_logger_writes_valid_jsonl_and_no_keystrokes(tmp_path: Path) -> None:
    log_file = tmp_path / "events.jsonl"
    logger = EventLogger(log_file, policy="normal")
    logger.log("DEVICE_ATTACHED", device={"vendor_id": "046d", "product_id": "c31c"}, detail="attached")
    logger.log("FINDING", device={"vendor_id": "046d", "product_id": "c31c"}, detail="mean_gap_ms=5.00")

    lines = log_file.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    for line in lines:
        obj = json.loads(line)
        assert set(obj.keys()) == {"timestamp", "event_type", "device", "detail", "policy"}
        assert "KEY_" not in line
        assert "typed" not in line


def test_logger_rejects_unknown_event_type(tmp_path: Path) -> None:
    logger = EventLogger(tmp_path / "events.jsonl")
    with pytest.raises(ValueError, match="Invalid event_type"):
        logger.log("BOGUS_EVENT")


@pytest.mark.skipif(os.name != "posix", reason="POSIX file mode 0600 check requires Linux/POSIX")
def test_logger_file_mode_0600(tmp_path: Path) -> None:
    log_file = tmp_path / "events.jsonl"
    EventLogger(log_file)
    mode = stat.S_IMODE(os.stat(log_file).st_mode)
    assert mode == 0o600
