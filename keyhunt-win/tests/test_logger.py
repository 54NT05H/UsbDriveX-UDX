"""Tests for keyhunt.core.logger."""

import json
from pathlib import Path

import pytest

from keyhunt.core.logger import EventLogger


def test_logger_writes_valid_jsonl_and_no_keystrokes(tmp_path: Path) -> None:
    log_path = tmp_path / "events.jsonl"
    logger = EventLogger(log_path, mode="normal")
    logger.log("DEVICE_ATTACHED", identity="046d:c31c", detail="keyboard attached")
    logger.log("FINDING", identity="046d:c31c", detail="SPEED: mean_gap_ms=5.00")

    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2
    for line in lines:
        obj = json.loads(line)
        assert set(obj.keys()) == {"timestamp", "event_type", "identity", "detail", "mode"}
        assert "VK_" not in line
        assert "typed" not in line


def test_logger_rejects_invalid_event_type(tmp_path: Path) -> None:
    logger = EventLogger(tmp_path / "events.jsonl")
    with pytest.raises(ValueError, match="Invalid event_type"):
        logger.log("INVALID_EVENT")
