"""Pure-logic keystroke timing and rate detectors (no Win32 or GUI calls)."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class Finding:
    """Structured detection result emitted by a detector."""

    kind: str
    detail: str
    timestamp: float
    device_id: str


class SpeedDetector:
    """Flags when the mean gap over a full sliding window is below fast_mean_ms."""

    def __init__(self, fast_mean_ms: float = 35.0, window_size: int = 10) -> None:
        if fast_mean_ms <= 0:
            raise ValueError("fast_mean_ms must be > 0")
        if window_size < 2:
            raise ValueError("window_size must be >= 2")
        self.fast_mean_ms = fast_mean_ms
        self.window_size = window_size
        self._last_ts: float | None = None
        self._gaps_ms: deque[float] = deque(maxlen=window_size)

    def reset(self) -> None:
        self._last_ts = None
        self._gaps_ms.clear()

    def process(self, timestamp: float, device_id: str) -> Finding | None:
        if self._last_ts is None:
            self._last_ts = timestamp
            return None
        gap_ms = max(0.0, (timestamp - self._last_ts) * 1000.0)
        self._last_ts = timestamp
        self._gaps_ms.append(gap_ms)
        if len(self._gaps_ms) < self.window_size:
            return None
        mean_ms = sum(self._gaps_ms) / len(self._gaps_ms)
        if mean_ms < self.fast_mean_ms:
            self.reset()
            return Finding(
                kind="SPEED",
                detail=f"mean_gap_ms={mean_ms:.2f} < fast_mean_ms={self.fast_mean_ms:.2f}",
                timestamp=timestamp,
                device_id=device_id,
            )
        return None


class TimingDetector:
    """Flags when a full window has low CV (< max_cv) AND fast mean gap (< fast_mean_ms)."""

    def __init__(
        self,
        fast_mean_ms: float = 35.0,
        max_cv: float = 0.25,
        window_size: int = 10,
    ) -> None:
        if fast_mean_ms <= 0:
            raise ValueError("fast_mean_ms must be > 0")
        if max_cv < 0:
            raise ValueError("max_cv must be >= 0")
        if window_size < 2:
            raise ValueError("window_size must be >= 2")
        self.fast_mean_ms = fast_mean_ms
        self.max_cv = max_cv
        self.window_size = window_size
        self._last_ts: float | None = None
        self._gaps_ms: deque[float] = deque(maxlen=window_size)

    def reset(self) -> None:
        self._last_ts = None
        self._gaps_ms.clear()

    def process(self, timestamp: float, device_id: str) -> Finding | None:
        if self._last_ts is None:
            self._last_ts = timestamp
            return None
        gap_ms = max(0.0, (timestamp - self._last_ts) * 1000.0)
        self._last_ts = timestamp
        self._gaps_ms.append(gap_ms)
        if len(self._gaps_ms) < self.window_size:
            return None
        n = len(self._gaps_ms)
        mean_ms = sum(self._gaps_ms) / n
        if mean_ms >= self.fast_mean_ms:
            return None
        if mean_ms == 0.0:
            cv = 0.0
        else:
            variance = sum((g - mean_ms) ** 2 for g in self._gaps_ms) / n
            cv = math.sqrt(variance) / mean_ms
        if cv < self.max_cv:
            self.reset()
            return Finding(
                kind="TIMING",
                detail=(
                    f"cv={cv:.3f} < max_cv={self.max_cv:.3f}, "
                    f"mean_gap_ms={mean_ms:.2f} < fast_mean_ms={self.fast_mean_ms:.2f}"
                ),
                timestamp=timestamp,
                device_id=device_id,
            )
        return None


class RateDetector:
    """Flags more than max_rate_per_sec key-downs in any 1-second window."""

    def __init__(self, max_rate_per_sec: int = 25) -> None:
        if max_rate_per_sec <= 0:
            raise ValueError("max_rate_per_sec must be > 0")
        self.max_rate_per_sec = max_rate_per_sec
        self._timestamps: deque[float] = deque()

    def reset(self) -> None:
        self._timestamps.clear()

    def process(self, timestamp: float, device_id: str) -> Finding | None:
        self._timestamps.append(timestamp)
        cutoff = timestamp - 1.0
        while self._timestamps and self._timestamps[0] < cutoff:
            self._timestamps.popleft()
        count = len(self._timestamps)
        if count > self.max_rate_per_sec:
            self.reset()
            return Finding(
                kind="RATE",
                detail=f"rate={count}/s > max_rate_per_sec={self.max_rate_per_sec}/s",
                timestamp=timestamp,
                device_id=device_id,
            )
        return None


class DeviceDetectors:
    """Per-device bundle of SpeedDetector, TimingDetector, and RateDetector."""

    def __init__(
        self,
        fast_mean_ms: float = 35.0,
        max_cv: float = 0.25,
        max_rate_per_sec: int = 25,
        window_size: int = 10,
    ) -> None:
        self.speed = SpeedDetector(fast_mean_ms=fast_mean_ms, window_size=window_size)
        self.timing = TimingDetector(
            fast_mean_ms=fast_mean_ms, max_cv=max_cv, window_size=window_size
        )
        self.rate = RateDetector(max_rate_per_sec=max_rate_per_sec)

    def reset(self) -> None:
        self.speed.reset()
        self.timing.reset()
        self.rate.reset()

    def evaluate(
        self, timestamp: float, device_id: str, *, exempt_speed_timing: bool = False
    ) -> list[Finding]:
        findings: list[Finding] = []
        if not exempt_speed_timing:
            f_speed = self.speed.process(timestamp, device_id)
            if f_speed is not None:
                findings.append(f_speed)
            f_timing = self.timing.process(timestamp, device_id)
            if f_timing is not None:
                findings.append(f_timing)
        f_rate = self.rate.process(timestamp, device_id)
        if f_rate is not None:
            findings.append(f_rate)
        return findings
