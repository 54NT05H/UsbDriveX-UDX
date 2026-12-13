"""Append-only JSON Lines logger for keyhunt events."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

VALID_EVENT_TYPES = frozenset(
    {
        "DEVICE_ATTACHED",
        "DEVICE_REMOVED",
        "UNKNOWN_DEVICE",
        "DEVICE_APPROVED",
        "FINDING",
        "RESPONSE_APPLIED",
        "UNLOCKED",
    }
)


def _serialize_device(device: Any) -> Any:
    if device is None:
        return None
    if hasattr(device, "to_dict") and callable(device.to_dict):
        return device.to_dict()
    if isinstance(device, (dict, str)):
        return device
    return str(device)


class EventLogger:
    """Append-only JSON Lines logger that creates its log file with mode 0600."""

    def __init__(self, log_path: str | Path, policy: str = "normal") -> None:
        self.path = Path(log_path)
        self.policy = policy
        self._ensure_file()

    def _ensure_file(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
        fd = os.open(str(self.path), flags, 0o600)
        os.close(fd)
        if os.name == "posix":
            os.chmod(self.path, 0o600)

    def log(
        self,
        event_type: str,
        device: Any = None,
        detail: str = "",
        policy: str | None = None,
        timestamp: datetime | None = None,
    ) -> dict[str, Any]:
        """Write a single JSONL event record and return it."""
        if event_type not in VALID_EVENT_TYPES:
            raise ValueError(f"Invalid event_type: {event_type}")
        ts = timestamp or datetime.now(timezone.utc)
        record = {
            "timestamp": ts.astimezone(timezone.utc).isoformat(),
            "event_type": event_type,
            "device": _serialize_device(device),
            "detail": detail,
            "policy": policy if policy is not None else self.policy,
        }
        line = json.dumps(record, separators=(",", ":")) + "\n"
        fd = os.open(str(self.path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            os.write(fd, line.encode("utf-8"))
        finally:
            os.close(fd)
        return record
