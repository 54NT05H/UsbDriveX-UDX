"""Offscreen GUI smoke tests and demo replay verification."""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from keyhunt.core.config import KeyHuntSettings
from keyhunt.core.focus import FocusChecker
from keyhunt.core.gate import DeviceGate
from keyhunt.core.logger import EventLogger
from keyhunt.core.monitor import HookKeyEvent, KeyboardMonitor
from keyhunt.core.response import ResponseEngine
from keyhunt.gui.about_page import AboutPage
from keyhunt.gui.dashboard import DashboardPage
from keyhunt.gui.devices_page import DevicesPage
from keyhunt.gui.events_page import EventsPage
from keyhunt.gui.main_window import MainWindow
from keyhunt.gui.scan_page import ScanPage
from keyhunt.gui.settings_page import SettingsPage

DEMO_DIR = Path(__file__).resolve().parent.parent / "demo"
if str(DEMO_DIR) not in sys.path:
    sys.path.insert(0, str(DEMO_DIR))

from human_sim import generate_human_timestamps  # type: ignore[import-not-found]
from virtual_keyboard import generate_uniform_timestamps  # type: ignore[import-not-found]


def test_gui_pages_and_main_window_construct(qtbot, tmp_path: Path) -> None:
    log_path = tmp_path / "events.jsonl"
    cfg = KeyHuntSettings(log_path=str(log_path), settings_path=tmp_path / "settings.json")
    logger = EventLogger(log_path)
    gate = DeviceGate(cfg, logger, enumerator=lambda: [])
    focus = FocusChecker(process_provider=lambda: "notepad.exe")
    resp = ResponseEngine(cfg, logger)
    mon = KeyboardMonitor(cfg, logger, gate, resp, focus, limited_mode=True)

    win = MainWindow(cfg, logger, gate, resp, mon, limited_mode=True)
    qtbot.addWidget(win)
    assert isinstance(win.dashboard_page, DashboardPage)
    assert isinstance(win.devices_page, DevicesPage)
    assert isinstance(win.scan_page, ScanPage)
    assert isinstance(win.events_page, EventsPage)
    assert isinstance(win.settings_page, SettingsPage)
    assert isinstance(win.about_page, AboutPage)
    win.quit_application()


def test_demo_replay_human_zero_findings_and_burst_one_finding(tmp_path: Path) -> None:
    log_path = tmp_path / "events.jsonl"
    cfg = KeyHuntSettings(
        protection_mode="normal",
        fast_mean_ms=35.0,
        max_cv=0.25,
        max_rate_per_sec=25,
        window_size=10,
        log_path=str(log_path),
    )
    logger = EventLogger(log_path)
    gate = DeviceGate(cfg, logger, enumerator=lambda: [])
    focus = FocusChecker(process_provider=lambda: "notepad.exe")
    resp = ResponseEngine(cfg, logger)
    mon = KeyboardMonitor(cfg, logger, gate, resp, focus, limited_mode=True)

    human_findings = []
    for ts in generate_human_timestamps(20, mean_ms=140.0, seed=42):
        human_findings.extend(mon.process_key_event(HookKeyEvent(ts, "human-dev")))
    assert human_findings == []

    # 11 key-downs at 5ms = 10 gaps -> SPEED + TIMING findings on 11th key
    burst_findings = []
    for ts in generate_uniform_timestamps(11, interval_ms=5.0, start=2000.0):
        burst_findings.extend(
            mon.process_key_event(HookKeyEvent(ts, "KeyHunt-Demo-Injected", injected=True))
        )
    assert len(burst_findings) >= 1
