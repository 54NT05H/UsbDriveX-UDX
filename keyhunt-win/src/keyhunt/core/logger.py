"""Append-only JSON Lines logger for KeyHunt for Windows."""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

VALID_EVENT_TYPES = frozenset(
    {
        "DEVICE_ATTACHED",
        "DEVICE_REMOVED",
        "UNKNOWN_DEVICE",
        "DEVICE_TRUSTED",
        "DEVICE_BLOCKED",
        "FINDING",
        "RESPONSE_APPLIED",
        "UNLOCKED",
        "SCAN_STARTED",
        "SCAN_FINISHED",
        "SCAN_MATCH",
        "CONFIG_ERROR",
    }
)


class EventLogger:
    """Thread-safe append-only JSON Lines logger."""

    def __init__(self, log_path: str | Path, mode: str = "normal") -> None:
        self.path = Path(log_path)
        self.mode = mode
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            fd = os.open(str(self.path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            os.close(fd)

    def log(
        self,
        event_type: str,
        identity: Any = None,
        detail: str = "",
        mode: str | None = None,
        timestamp: datetime | None = None,
    ) -> dict[str, Any]:
        if event_type not in VALID_EVENT_TYPES:
            raise ValueError(f"Invalid event_type: {event_type}")
        ts = timestamp or datetime.now(timezone.utc)
        record = {
            "timestamp": ts.astimezone(timezone.utc).isoformat(),
            "event_type": event_type,
            "identity": identity,
            "detail": detail,
            "mode": mode if mode is not None else self.mode,
        }
        line = json.dumps(record, separators=(",", ":")) + "\n"
        with self._lock:
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(line)
        return record
