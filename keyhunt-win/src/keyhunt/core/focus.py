"""Foreground window process check with 250 ms caching."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Callable

from keyhunt.core.detectors import Finding


class FocusStatus(str, Enum):
    OK = "OK"
    FLAG = "FLAG"
    EXEMPT = "EXEMPT"


@dataclass(frozen=True)
class FocusResult:
    status: FocusStatus
    process_name: str = ""
    finding: Finding | None = None


def query_foreground_process_name() -> str | None:
    """Return the executable basename of the current foreground window (Win32)."""
    if os.name != "nt":
        return None
    try:
        from keyhunt.core.winapi import get_foreground_process_path

        full_path = get_foreground_process_path()
        if not full_path:
            return None
        return Path(full_path).name
    except Exception:
        return None


class FocusChecker:
    """Polls foreground process name at most every 250 ms and caches the result."""

    def __init__(
        self,
        window_blacklist: list[str] | None = None,
        autotype_allowlist: list[str] | None = None,
        process_provider: Callable[[], str | None] | None = None,
        clock: Callable[[], float] | None = None,
        poll_interval_seconds: float = 0.25,
    ) -> None:
        self.blacklist = {p.lower() for p in (window_blacklist or [])}
        self.allowlist = {p.lower() for p in (autotype_allowlist or [])}
        self._provider = process_provider or query_foreground_process_name
        self._clock = clock or time.monotonic
        self._poll_interval = poll_interval_seconds
        self._last_poll_at: float | None = None
        self._cached_proc: str | None = None

    def update_lists(
        self, window_blacklist: list[str], autotype_allowlist: list[str]
    ) -> None:
        self.blacklist = {p.lower() for p in window_blacklist}
        self.allowlist = {p.lower() for p in autotype_allowlist}

    def check(self, timestamp: float, device_id: str) -> FocusResult:
        now = self._clock()
        if (
            self._last_poll_at is None
            or (now - self._last_poll_at) >= self._poll_interval
        ):
            self._cached_proc = self._provider()
            self._last_poll_at = now

        proc = self._cached_proc
        if not proc:
            return FocusResult(status=FocusStatus.OK, process_name="")

        lowered = proc.lower()
        if lowered in self.allowlist:
            return FocusResult(status=FocusStatus.EXEMPT, process_name=proc)
        if lowered in self.blacklist:
            return FocusResult(
                status=FocusStatus.FLAG,
                process_name=proc,
                finding=Finding(
                    kind="FOCUS",
                    detail=f"foreground process '{proc}' is in window_blacklist",
                    timestamp=timestamp,
                    device_id=device_id,
                ),
            )
        return FocusResult(status=FocusStatus.OK, process_name=proc)
