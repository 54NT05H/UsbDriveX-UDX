"""Tests for keyhunt.core.response (injected clock, no sleeping)."""

from pathlib import Path

from keyhunt.core.config import KeyHuntSettings, hash_password
from keyhunt.core.detectors import Finding
from keyhunt.core.logger import EventLogger
from keyhunt.core.response import ResponseEngine


class FakeClock:
    def __init__(self, now: float = 100.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _finding(dev_id: str, ts: float) -> Finding:
    return Finding(kind="SPEED", detail="mean_gap_ms=5.0", timestamp=ts, device_id=dev_id)


def test_all_four_modes(tmp_path: Path) -> None:
    log_path = tmp_path / "events.jsonl"
    clock = FakeClock()

    # logonly
    cfg = KeyHuntSettings(protection_mode="logonly", log_path=str(log_path))
    eng = ResponseEngine(cfg, EventLogger(log_path), clock=clock)
    assert eng.handle_finding(_finding("d1", clock())) == "logonly"
    assert not eng.is_suppressed("d1")

    # sneaky
    cfg.protection_mode = "sneaky"
    cfg.sneaky_drop_count = 3
    assert eng.handle_finding(_finding("d2", clock())) == "sneaky"
    assert eng.should_drop_sneaky("d2") is True
    assert eng.should_drop_sneaky("d2") is True
    assert eng.should_drop_sneaky("d2") is True
    assert eng.should_drop_sneaky("d2") is False

    # normal
    cfg.protection_mode = "normal"
    cfg.block_seconds = 10.0
    assert eng.handle_finding(_finding("d3", clock())) == "normal"
    assert eng.is_suppressed("d3") is True
    clock.advance(10.0)
    assert eng.tick() == ["d3"]
    assert eng.is_suppressed("d3") is False


def test_escalation_after_three_findings_in_60s(tmp_path: Path) -> None:
    log_path = tmp_path / "events.jsonl"
    clock = FakeClock()
    cfg = KeyHuntSettings(
        protection_mode="logonly",
        escalation_count=3,
        escalation_window_seconds=60.0,
        unlock_password_hash=hash_password("secret"),
        log_path=str(log_path),
    )
    eng = ResponseEngine(cfg, EventLogger(log_path), clock=clock)

    assert eng.handle_finding(_finding("d1", clock())) == "logonly"
    clock.advance(10.0)
    assert eng.handle_finding(_finding("d1", clock())) == "logonly"
    clock.advance(10.0)
    assert eng.handle_finding(_finding("d1", clock())) == "paranoid"
    assert eng.is_suppressed("d1") is True


def test_paranoid_unlock_and_30s_cooldown(tmp_path: Path) -> None:
    log_path = tmp_path / "events.jsonl"
    clock = FakeClock()
    cfg = KeyHuntSettings(
        protection_mode="paranoid",
        unlock_password_hash=hash_password("right-pass"),
        log_path=str(log_path),
    )
    eng = ResponseEngine(cfg, EventLogger(log_path), clock=clock)
    eng.handle_finding(_finding("d1", clock()))
    assert eng.has_any_paranoid_lock() is True

    assert eng.try_unlock("bad1").success is False
    assert eng.try_unlock("bad2").success is False
    res3 = eng.try_unlock("bad3")
    assert res3.success is False
    assert res3.cooldown_remaining == 30.0

    # Even right password is blocked during 30s cooldown
    assert eng.try_unlock("right-pass").success is False

    clock.advance(30.0)
    assert eng.try_unlock("right-pass").success is True
    assert eng.is_suppressed("d1") is False


def test_emergency_unlock_releases_all_and_pauses(tmp_path: Path) -> None:
    log_path = tmp_path / "events.jsonl"
    clock = FakeClock()
    cfg = KeyHuntSettings(
        protection_mode="paranoid",
        unlock_password_hash=hash_password("pw"),
        log_path=str(log_path),
    )
    eng = ResponseEngine(cfg, EventLogger(log_path), clock=clock)
    eng.handle_finding(_finding("d1", clock()))
    eng.emergency_unlock_all()
    assert eng.paused is True
    assert eng.is_suppressed("d1") is False
