"""Set up the Qt app, shared services, and event loop."""

from __future__ import annotations

import sys
import threading
import traceback
from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import QLockFile
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from keyhunt.core.config import (
    ConfigError,
    KeyHuntSettings,
    get_app_data_dir,
    load_settings,
    resource_path,
)
from keyhunt.core.focus import FocusChecker
from keyhunt.core.gate import DeviceGate
from keyhunt.core.logger import EventLogger
from keyhunt.core.monitor import KeyboardMonitor
from keyhunt.core.response import ResponseEngine
from keyhunt.core.winapi import is_admin, relaunch_elevated
from keyhunt.gui.dialogs import FirstRunWizard
from keyhunt.gui.main_window import MainWindow
from keyhunt.gui.theme import apply_system_theme


def _write_crash_report(exc_type, exc_value, exc_tb) -> Path:
    crash_dir = get_app_data_dir() / "logs"
    crash_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    crash_file = crash_dir / f"crash_{ts}.log"
    text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
    crash_file.write_text(text, encoding="utf-8")
    return crash_file


def _install_crash_hook() -> None:
    def _handle(exc_type, exc_value, exc_tb) -> None:
        crash_file = _write_crash_report(exc_type, exc_value, exc_tb)
        if QApplication.instance() is not None:
            QMessageBox.critical(
                None,
                "KeyHunt Unexpected Error",
                f"An unexpected error occurred and has been saved to:\n{crash_file}",
            )

    sys.excepthook = _handle


def _relaunch_current_app() -> bool:
    if getattr(sys, "frozen", False):
        return relaunch_elevated(sys.executable, "")
    return relaunch_elevated(sys.executable, f'"{Path(__file__).resolve().parent / "main.py"}"')


def run_app(argv: list[str] | None = None) -> int:
    app = QApplication(argv if argv is not None else sys.argv)
    app.setApplicationName("KeyHunt")
    apply_system_theme(app)
    _install_crash_hook()

    app_data = get_app_data_dir()
    app_data.mkdir(parents=True, exist_ok=True)
    lock_file = QLockFile(str(app_data / "keyhunt.lock"))
    lock_file.setStaleLockTime(0)
    if not lock_file.tryLock(100):
        QMessageBox.information(
            None,
            "KeyHunt Already Running",
            "Another instance of KeyHunt is already running (check the system tray).",
        )
        return 0

    try:
        settings = load_settings()
    except ConfigError as exc:
        QMessageBox.warning(
            None,
            "Configuration Error",
            f"Settings failed validation and defaults will be used:\n{exc}",
        )
        settings = KeyHuntSettings()

    logger = EventLogger(settings.log_path, mode=settings.protection_mode)
    elevated = is_admin()
    limited_mode = not elevated

    if not settings.first_run_completed:
        wiz = FirstRunWizard(
            settings,
            is_admin=elevated,
            on_elevate_requested=_relaunch_current_app,
        )
        if wiz.exec() == 0 and is_admin() is False:
            # User clicked Relaunch as Administrator
            lock_file.unlock()
            return 0
    elif not elevated:
        reply = QMessageBox.question(
            None,
            "Administrator Rights Recommended",
            "KeyHunt is not running as Administrator.\n\n"
            "Without elevation, monitoring and USB scanning still work, "
            "but input blocking is disabled (limited mode).\n\n"
            "Relaunch as Administrator now?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes and _relaunch_current_app():
            lock_file.unlock()
            return 0

    icon_path = resource_path("assets/icon.ico")
    icon = QIcon(str(icon_path)) if icon_path.exists() else QIcon()

    gate = DeviceGate(settings, logger)
    focus = FocusChecker(
        window_blacklist=settings.window_blacklist,
        autotype_allowlist=settings.autotype_allowlist,
    )
    def _schedule_release(delay: float, fn) -> threading.Timer:
        t = threading.Timer(delay, fn)
        t.daemon = True
        t.start()
        return t

    response = ResponseEngine(
        settings=settings,
        logger=logger,
        schedule_fn=_schedule_release,
    )
    monitor = KeyboardMonitor(
        settings=settings,
        logger=logger,
        gate=gate,
        response=response,
        focus=focus,
        limited_mode=limited_mode,
    )

    window = MainWindow(
        settings=settings,
        logger=logger,
        gate=gate,
        response=response,
        monitor=monitor,
        limited_mode=limited_mode,
        icon=icon,
    )
    window.show()
    monitor.start()
    try:
        return app.exec()
    finally:
        monitor.stop()
        lock_file.unlock()
