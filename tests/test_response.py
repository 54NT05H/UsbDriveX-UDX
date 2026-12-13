"""Tests for keyhunt.response."""

import json
from pathlib import Path

from keyhunt.config import KeyhuntConfig, hash_password
from keyhunt.detector import Finding
from keyhunt.logger import EventLogger
from keyhunt.response import ResponseEngine


class FakeDevice:
    def __init__(self, event_path: str = "/dev/input/event99") -> None:
        self.event_path = event_path
        self.stable_key = event_path
        self.grabbed = False
        self.grab_calls = 0
        self.ungrab_calls = 0

    def grab(self) -> None:
        self.grabbed = True
        self.grab_calls += 1

    def ungrab(self) -> None:
        self.grabbed = False
        self.ungrab_calls += 1

    def to_dict(self) -> dict[str, str]:
        return {"event_path": self.event_path}


class FakeClock:
    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _make_finding(dev: FakeDevice, ts: float) -> Finding:
    return Finding(kind="SPEED", detail="mean_gap_ms=5.0", timestamp=ts, device=dev)


def test_logonly_policy(tmp_path: Path) -> None:
    log_path = tmp_path / "events.jsonl"
    cfg = KeyhuntConfig(policy="logonly", log_path=str(log_path))
    logger = EventLogger(log_path, policy="logonly")
    clock = FakeClock()
    engine = ResponseEngine(cfg, logger, clock=clock)
    dev = FakeDevice()

    applied = engine.handle_finding(_make_finding(dev, clock()))
    assert applied == "logonly"
    assert not dev.grabbed
    records = [json.loads(line) for line in log_path.read_text().splitlines()]
    assert [r["event_type"] for r in records] == ["FINDING", "RESPONSE_APPLIED"]


def test_normal_policy_grabs_and_releases_after_block_seconds(tmp_path: Path) -> None:
    log_path = tmp_path / "events.jsonl"
    cfg = KeyhuntConfig(policy="normal", block_seconds=10.0, log_path=str(log_path))
    logger = EventLogger(log_path, policy="normal")
    clock = FakeClock(100.0)
    engine = ResponseEngine(cfg, logger, clock=clock)
    dev = FakeDevice()

    engine.handle_finding(_make_finding(dev, clock()))
    assert dev.grabbed is True

    clock.advance(5.0)
    assert engine.tick() == []
    assert dev.grabbed is True

    clock.advance(5.0)
    released = engine.tick()
    assert len(released) == 1
    assert dev.grabbed is False


def test_sneaky_policy_drops_n_key_downs(tmp_path: Path) -> None:
    log_path = tmp_path / "events.jsonl"
    cfg = KeyhuntConfig(policy="sneaky", sneaky_drop_count=3, log_path=str(log_path))
    logger = EventLogger(log_path, policy="sneaky")
    clock = FakeClock()
    engine = ResponseEngine(cfg, logger, clock=clock)
    dev = FakeDevice()

    engine.handle_finding(_make_finding(dev, clock()))
    assert not dev.grabbed
    assert engine.should_drop_event(dev) is True
    assert engine.should_drop_event(dev) is True
    assert engine.should_drop_event(dev) is True
    assert engine.should_drop_event(dev) is False


def test_paranoid_policy_stays_locked_until_correct_password(tmp_path: Path) -> None:
    log_path = tmp_path / "events.jsonl"
    cfg = KeyhuntConfig(
        policy="paranoid",
        unlock_password_hash=hash_password("correct-horse"),
        log_path=str(log_path),
    )
    logger = EventLogger(log_path, policy="paranoid")
    clock = FakeClock()
    engine = ResponseEngine(cfg, logger, clock=clock)
    dev = FakeDevice()

    engine.handle_finding(_make_finding(dev, clock()))
    assert dev.grabbed is True
    assert engine.try_unlock(dev, "wrong-password") is False
    assert dev.grabbed is True
    assert engine.try_unlock(dev, "correct-horse") is True
    assert dev.grabbed is False


def test_repeat_finding_within_window_escalates_to_paranoid(tmp_path: Path) -> None:
    log_path = tmp_path / "events.jsonl"
    cfg = KeyhuntConfig(
        policy="logonly",
        escalation_window_seconds=60.0,
        unlock_password_hash=hash_password("unlock123"),
        log_path=str(log_path),
    )
    logger = EventLogger(log_path, policy="logonly")
    clock = FakeClock(100.0)
    engine = ResponseEngine(cfg, logger, clock=clock)
    dev = FakeDevice()

    assert engine.handle_finding(_make_finding(dev, clock())) == "logonly"
    assert dev.grabbed is False

    clock.advance(30.0)
    assert engine.handle_finding(_make_finding(dev, clock())) == "paranoid"
    assert dev.grabbed is True
