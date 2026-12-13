"""Integration tests replaying demo timing data and exercising CLI commands."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from keyhunt.cli import main as cli_main
from keyhunt.config import AllowlistEntry, KeyhuntConfig
from keyhunt.devices import DeviceIdentity, DiscoveredDevice
from keyhunt.gate import DeviceGate
from keyhunt.logger import EventLogger
from keyhunt.monitor import KeyboardMonitor, KeyDownEvent
from keyhunt.window import WindowDetector

DEMO_DIR = Path(__file__).resolve().parent.parent / "demo"
if str(DEMO_DIR) not in sys.path:
    sys.path.insert(0, str(DEMO_DIR))

from human_sim import generate_human_timestamps  # type: ignore[import-not-found]
from virtual_keyboard import generate_uniform_timestamps  # type: ignore[import-not-found]


class DummyHandle:
    def __init__(self) -> None:
        self.grabbed = False

    def grab(self) -> None:
        self.grabbed = True

    def ungrab(self) -> None:
        self.grabbed = False


def _make_monitor(tmp_path: Path, policy: str = "normal") -> tuple[KeyboardMonitor, Path, DiscoveredDevice]:
    log_path = tmp_path / "events.jsonl"
    cfg = KeyhuntConfig(
        policy=policy,
        block_seconds=5.0,
        fast_mean_ms=25.0,
        max_cv=0.25,
        max_rate_per_sec=25,
        window_size=10,
        allowlist=[AllowlistEntry("046d", "c31c", "Demo KB")],
        log_path=str(log_path),
    )
    logger = EventLogger(log_path, policy=policy)
    gate = DeviceGate(cfg, logger, discover_fn=lambda: [])
    win = WindowDetector(x11_available=False)
    mon = KeyboardMonitor(cfg, logger, gate, window_detector=win)
    dev = DiscoveredDevice(
        identity=DeviceIdentity("046d", "c31c", "Demo KB", "usb-1", "/dev/input/event99"),
        handle=DummyHandle(),
    )
    return mon, log_path, dev


def test_human_sim_replay_produces_zero_findings(tmp_path: Path) -> None:
    mon, log_path, dev = _make_monitor(tmp_path)
    timestamps = generate_human_timestamps(count=20, mean_ms=140.0, seed=42)

    async def _run() -> None:
        for ts in timestamps:
            await mon.queue.put(KeyDownEvent(device=dev, timestamp=ts))
        while not mon.queue.empty():
            ev = await mon.queue.get()
            mon.process_event(ev)
            mon.queue.task_done()

    asyncio.run(_run())
    lines = log_path.read_text(encoding="utf-8").splitlines()
    assert lines == []
    assert dev.handle.grabbed is False


def test_virtual_keyboard_replay_triggers_finding_and_grabs(tmp_path: Path) -> None:
    mon, log_path, dev = _make_monitor(tmp_path, policy="normal")
    # 11 key-downs at 5 ms intervals -> 10 gaps (full window) -> 1 SPEED + 1 TIMING finding
    timestamps = generate_uniform_timestamps(count=11, interval_ms=5.0)

    async def _run() -> None:
        for ts in timestamps:
            await mon.queue.put(KeyDownEvent(device=dev, timestamp=ts))
        while not mon.queue.empty():
            ev = await mon.queue.get()
            mon.process_event(ev)
            mon.queue.task_done()

    asyncio.run(_run())
    records = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
    findings = [r for r in records if r["event_type"] == "FINDING"]
    assert len(findings) >= 1
    assert dev.handle.grabbed is True


def test_cli_selftest_exits_zero() -> None:
    assert cli_main(["selftest"]) == 0


def test_cli_check_config_rejects_broken(tmp_path: Path, capsys) -> None:
    broken = tmp_path / "broken.toml"
    broken.write_text('policy = "invalid_policy"\n', encoding="utf-8")
    rc = cli_main(["--config", str(broken), "check-config"])
    assert rc != 0
    err = capsys.readouterr().err
    assert "Configuration error" in err


def test_cli_run_non_root_fails_cleanly(tmp_path: Path, capsys) -> None:
    cfg_file = tmp_path / "keyhunt.toml"
    cfg_file.write_text('policy = "normal"\n', encoding="utf-8")
    rc = cli_main(["--config", str(cfg_file), "run"])
    assert rc != 0
    err = capsys.readouterr().err
    assert "root" in err.lower()
