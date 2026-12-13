"""Policy response engine with non-blocking scheduled timers and escalation."""

from __future__ import annotations

import getpass
import time
from dataclasses import dataclass
from typing import Any, Callable

from keyhunt.config import KeyhuntConfig, verify_password
from keyhunt.detector import Finding
from keyhunt.logger import EventLogger


@dataclass
class DeviceResponseState:
    """Tracks lock, timer, drop counter, and escalation state for a device."""

    device: Any
    grabbed: bool = False
    locked_paranoid: bool = False
    release_at: float | None = None
    sneaky_drops_remaining: int = 0
    last_finding_at: float | None = None


def _device_key(device: Any) -> str:
    if hasattr(device, "stable_key"):
        return str(device.stable_key)
    if hasattr(device, "event_path"):
        return str(device.event_path)
    return str(device)


class ResponseEngine:
    """Applies configured response policies to detector Findings."""

    def __init__(
        self,
        config: KeyhuntConfig,
        logger: EventLogger,
        clock: Callable[[], float] | None = None,
        schedule_fn: Callable[[float, Callable[[], None]], Any] | None = None,
        password_prompt: Callable[[str], str] | None = None,
    ) -> None:
        self.config = config
        self.logger = logger
        self.clock = clock or time.monotonic
        self.schedule_fn = schedule_fn
        self.password_prompt = password_prompt or (
            lambda prompt: getpass.getpass(prompt)
        )
        self._states: dict[str, DeviceResponseState] = {}

    def get_state(self, device: Any) -> DeviceResponseState | None:
        return self._states.get(_device_key(device))

    def _ensure_state(self, device: Any) -> DeviceResponseState:
        key = _device_key(device)
        state = self._states.get(key)
        if state is None:
            state = DeviceResponseState(device=device)
            self._states[key] = state
        else:
            state.device = device
        return state

    def should_drop_event(self, device: Any) -> bool:
        """Return True and decrement counter if a sneaky-mode drop is active."""
        state = self._states.get(_device_key(device))
        if state is None or state.sneaky_drops_remaining <= 0:
            return False
        state.sneaky_drops_remaining -= 1
        return True

    def _effective_policy(self, state: DeviceResponseState, now: float) -> tuple[str, bool]:
        escalated = False
        if (
            state.last_finding_at is not None
            and (now - state.last_finding_at) <= self.config.escalation_window_seconds
        ):
            escalated = True
            return "paranoid", escalated
        return self.config.policy, escalated

    def handle_finding(self, finding: Finding, device_handle: Any | None = None) -> str:
        """Log finding, evaluate escalation, and apply the effective policy."""
        now = self.clock()
        target = device_handle if device_handle is not None else finding.device
        state = self._ensure_state(target)
        effective_policy, escalated = self._effective_policy(state, now)
        state.last_finding_at = now

        # Always log the finding BEFORE acting
        self.logger.log(
            "FINDING",
            device=finding.device,
            detail=f"{finding.kind}: {finding.detail}",
            policy=effective_policy,
        )

        escalation_note = " (escalated from repeat finding)" if escalated else ""

        if effective_policy == "logonly":
            self.logger.log(
                "RESPONSE_APPLIED",
                device=finding.device,
                detail=f"logonly: no action taken{escalation_note}",
                policy=effective_policy,
            )
            return effective_policy

        if effective_policy == "sneaky":
            state.sneaky_drops_remaining = self.config.sneaky_drop_count
            self.logger.log(
                "RESPONSE_APPLIED",
                device=finding.device,
                detail=(
                    f"sneaky: dropping next {self.config.sneaky_drop_count} "
                    f"key-downs{escalation_note}"
                ),
                policy=effective_policy,
            )
            return effective_policy

        if effective_policy == "normal":
            self._grab_device(state)
            state.release_at = now + self.config.block_seconds
            if self.schedule_fn is not None:
                key = _device_key(target)
                self.schedule_fn(
                    self.config.block_seconds,
                    lambda k=key: self._release_if_due(k),
                )
            self.logger.log(
                "RESPONSE_APPLIED",
                device=finding.device,
                detail=(
                    f"normal: grabbed device for {self.config.block_seconds:.1f}s"
                    f"{escalation_note}"
                ),
                policy=effective_policy,
            )
            return effective_policy

        if effective_policy == "paranoid":
            self._grab_device(state)
            state.locked_paranoid = True
            state.release_at = None
            self.logger.log(
                "RESPONSE_APPLIED",
                device=finding.device,
                detail=f"paranoid: device locked until password unlock{escalation_note}",
                policy=effective_policy,
            )
            return effective_policy

        return effective_policy

    def _grab_device(self, state: DeviceResponseState) -> None:
        if not state.grabbed and hasattr(state.device, "grab"):
            state.device.grab()
        state.grabbed = True

    def _ungrab_device(self, state: DeviceResponseState) -> None:
        if state.grabbed and hasattr(state.device, "ungrab"):
            state.device.ungrab()
        state.grabbed = False

    def _release_if_due(self, key: str) -> bool:
        state = self._states.get(key)
        if state is None or state.locked_paranoid or state.release_at is None:
            return False
        if self.clock() >= state.release_at:
            self._ungrab_device(state)
            state.release_at = None
            self.logger.log(
                "UNLOCKED",
                device=state.device,
                detail="normal: block timer expired, device released",
                policy="normal",
            )
            return True
        return False

    def tick(self) -> list[str]:
        """Check scheduled normal-mode releases against the injected clock."""
        released: list[str] = []
        for key in list(self._states.keys()):
            if self._release_if_due(key):
                released.append(key)
        return released

    def try_unlock(self, device: Any, password: str) -> bool:
        """Attempt to unlock a paranoid-locked device with the given password."""
        key = _device_key(device)
        state = self._states.get(key)
        if state is None or not state.locked_paranoid:
            return False
        if not verify_password(password, self.config.unlock_password_hash):
            return False
        state.locked_paranoid = False
        self._ungrab_device(state)
        self.logger.log(
            "UNLOCKED",
            device=state.device,
            detail="paranoid: unlocked with valid password",
            policy="paranoid",
        )
        return True

    def prompt_unlock(self, device: Any, max_attempts: int = 3) -> bool:
        """Prompt locally for the unlock password up to max_attempts times."""
        for _ in range(max_attempts):
            candidate = self.password_prompt("keyhunt paranoid unlock password: ")
            if self.try_unlock(device, candidate):
                return True
        return False
