"""Policy response engine with non-blocking timers, escalation, and unlock cooldown."""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

from keyhunt.core.config import KeyHuntSettings, verify_password
from keyhunt.core.detectors import Finding
from keyhunt.core.logger import EventLogger


@dataclass
class DeviceLockState:
    device_id: str
    suppressed: bool = False
    locked_paranoid: bool = False
    release_at: float | None = None
    sneaky_drops_remaining: int = 0
    finding_times: deque[float] = field(default_factory=deque)


@dataclass(frozen=True)
class UnlockResult:
    success: bool
    cooldown_remaining: float = 0.0
    message: str = ""


class ResponseEngine:
    """Applies protection_mode to Findings and manages suppression/unlock state."""

    MAX_FAILED_ATTEMPTS = 3
    COOLDOWN_SECONDS = 30.0

    def __init__(
        self,
        settings: KeyHuntSettings,
        logger: EventLogger,
        clock: Callable[[], float] | None = None,
        schedule_fn: Callable[[float, Callable[[], None]], object] | None = None,
        on_state_changed: Callable[[], None] | None = None,
    ) -> None:
        self.settings = settings
        self.logger = logger
        self.clock = clock or time.monotonic
        self.schedule_fn = schedule_fn
        self.on_state_changed = on_state_changed
        self._lock = threading.Lock()
        self._states: dict[str, DeviceLockState] = {}
        self._failed_attempts = 0
        self._cooldown_until: float | None = None
        self._paused = False

    @property
    def paused(self) -> bool:
        with self._lock:
            return self._paused

    def set_paused(self, paused: bool) -> None:
        with self._lock:
            self._paused = paused
        if self.on_state_changed:
            self.on_state_changed()

    def is_suppressed(self, device_id: str) -> bool:
        with self._lock:
            if self._paused:
                return False
            st = self._states.get(device_id)
            return bool(st and st.suppressed)

    def has_any_paranoid_lock(self) -> bool:
        with self._lock:
            return any(st.locked_paranoid for st in self._states.values())

    def has_any_lock(self) -> bool:
        with self._lock:
            return any(st.suppressed for st in self._states.values())

    def should_drop_sneaky(self, device_id: str) -> bool:
        with self._lock:
            if self._paused:
                return False
            st = self._states.get(device_id)
            if st is None or st.sneaky_drops_remaining <= 0:
                return False
            st.sneaky_drops_remaining -= 1
            return True

    def handle_finding(self, finding: Finding) -> str:
        """Log finding before acting, check 3-in-60s escalation, and apply mode."""
        now = self.clock()
        with self._lock:
            st = self._states.get(finding.device_id)
            if st is None:
                st = DeviceLockState(device_id=finding.device_id)
                self._states[finding.device_id] = st

            cutoff = now - self.settings.escalation_window_seconds
            while st.finding_times and st.finding_times[0] < cutoff:
                st.finding_times.popleft()
            st.finding_times.append(now)

            escalated = len(st.finding_times) >= self.settings.escalation_count
            effective_mode = "paranoid" if escalated else self.settings.protection_mode

        self.logger.log(
            "FINDING",
            identity=finding.device_id,
            detail=f"{finding.kind}: {finding.detail}",
            mode=effective_mode,
        )

        esc_note = " (escalated: 3+ findings within 60s)" if escalated else ""

        if effective_mode == "logonly":
            self.logger.log(
                "RESPONSE_APPLIED",
                identity=finding.device_id,
                detail=f"logonly: no input suppressed{esc_note}",
                mode=effective_mode,
            )
            return effective_mode

        if effective_mode == "sneaky":
            with self._lock:
                st.sneaky_drops_remaining = self.settings.sneaky_drop_count
            self.logger.log(
                "RESPONSE_APPLIED",
                identity=finding.device_id,
                detail=f"sneaky: dropping next {self.settings.sneaky_drop_count} key-downs{esc_note}",
                mode=effective_mode,
            )
            return effective_mode

        if effective_mode == "normal":
            with self._lock:
                st.suppressed = True
                st.release_at = now + self.settings.block_seconds
            if self.schedule_fn is not None:
                dev_id = finding.device_id
                self.schedule_fn(
                    self.settings.block_seconds,
                    lambda d=dev_id: self._release_if_due(d),
                )
            self.logger.log(
                "RESPONSE_APPLIED",
                identity=finding.device_id,
                detail=f"normal: input suppressed for {self.settings.block_seconds:.1f}s{esc_note}",
                mode=effective_mode,
            )
            if self.on_state_changed:
                self.on_state_changed()
            return effective_mode

        # paranoid
        with self._lock:
            st.suppressed = True
            st.locked_paranoid = True
            st.release_at = None
        self.logger.log(
            "RESPONSE_APPLIED",
            identity=finding.device_id,
            detail=f"paranoid: device locked until password unlock{esc_note}",
            mode=effective_mode,
        )
        if self.on_state_changed:
            self.on_state_changed()
        return effective_mode

    def _release_if_due(self, device_id: str) -> bool:
        now = self.clock()
        with self._lock:
            st = self._states.get(device_id)
            if st is None or st.locked_paranoid or st.release_at is None:
                return False
            if now < st.release_at:
                return False
            st.suppressed = False
            st.release_at = None
        self.logger.log(
            "UNLOCKED",
            identity=device_id,
            detail="normal: block_seconds timer expired",
            mode="normal",
        )
        if self.on_state_changed:
            self.on_state_changed()
        return True

    def tick(self) -> list[str]:
        """Evaluate scheduled normal-mode releases against the injected clock."""
        with self._lock:
            ids = list(self._states.keys())
        return [dev_id for dev_id in ids if self._release_if_due(dev_id)]

    def try_unlock(self, password: str) -> UnlockResult:
        """Attempt to unlock all paranoid-locked devices, enforcing 30s cooldown after 3 failures."""
        now = self.clock()
        with self._lock:
            if self._cooldown_until is not None and now < self._cooldown_until:
                rem = self._cooldown_until - now
                return UnlockResult(
                    success=False,
                    cooldown_remaining=rem,
                    message=f"Too many failed attempts. Wait {rem:.0f}s.",
                )
            if self._cooldown_until is not None and now >= self._cooldown_until:
                self._cooldown_until = None
                self._failed_attempts = 0

        if verify_password(password, self.settings.unlock_password_hash):
            unlocked_ids: list[str] = []
            with self._lock:
                self._failed_attempts = 0
                self._cooldown_until = None
                for st in self._states.values():
                    if st.locked_paranoid or st.suppressed:
                        st.locked_paranoid = False
                        st.suppressed = False
                        st.release_at = None
                        unlocked_ids.append(st.device_id)
            for dev_id in unlocked_ids:
                self.logger.log(
                    "UNLOCKED",
                    identity=dev_id,
                    detail="paranoid: unlocked with password",
                    mode="paranoid",
                )
            if self.on_state_changed:
                self.on_state_changed()
            return UnlockResult(success=True, message="Unlocked.")

        with self._lock:
            self._failed_attempts += 1
            if self._failed_attempts >= self.MAX_FAILED_ATTEMPTS:
                self._cooldown_until = now + self.COOLDOWN_SECONDS
                return UnlockResult(
                    success=False,
                    cooldown_remaining=self.COOLDOWN_SECONDS,
                    message="3 wrong attempts. Locked for 30s cooldown.",
                )
            left = self.MAX_FAILED_ATTEMPTS - self._failed_attempts
            return UnlockResult(
                success=False,
                message=f"Incorrect password ({left} attempt(s) remaining).",
            )

    def emergency_unlock_all(self) -> None:
        """Ctrl+Alt+Shift+K: release all locks and pause protection."""
        released: list[str] = []
        with self._lock:
            self._paused = True
            self._failed_attempts = 0
            self._cooldown_until = None
            for st in self._states.values():
                if st.suppressed or st.locked_paranoid or st.sneaky_drops_remaining > 0:
                    st.suppressed = False
                    st.locked_paranoid = False
                    st.release_at = None
                    st.sneaky_drops_remaining = 0
                    released.append(st.device_id)
        for dev_id in released:
            self.logger.log(
                "UNLOCKED",
                identity=dev_id,
                detail="emergency hotkey Ctrl+Alt+Shift+K released all locks",
                mode=self.settings.protection_mode,
            )
        if self.on_state_changed:
            self.on_state_changed()
