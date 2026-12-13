"""Main application window with left sidebar navigation and thread-safe Qt signals."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCloseEvent, QIcon
from PySide6.QtWidgets import (
    QHBoxLayout,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QWidget,
)

from keyhunt.core.config import KeyHuntSettings
from keyhunt.core.detectors import Finding
from keyhunt.core.gate import DeviceGate
from keyhunt.core.logger import EventLogger
from keyhunt.core.monitor import KeyboardMonitor
from keyhunt.core.response import ResponseEngine
from keyhunt.core.scanner import list_removable_drives
from keyhunt.gui.about_page import AboutPage
from keyhunt.gui.dashboard import DashboardPage
from keyhunt.gui.devices_page import DevicesPage
from keyhunt.gui.dialogs import ParanoidUnlockDialog
from keyhunt.gui.events_page import EventsPage
from keyhunt.gui.scan_page import ScanPage
from keyhunt.gui.settings_page import SettingsPage
from keyhunt.gui.tray import KeyHuntTray


class MainWindow(QMainWindow):
    finding_signal = Signal(object)
    devices_changed_signal = Signal()
    state_changed_signal = Signal()
    drive_arrived_signal = Signal()

    def __init__(
        self,
        settings: KeyHuntSettings,
        logger: EventLogger,
        gate: DeviceGate,
        response: ResponseEngine,
        monitor: KeyboardMonitor,
        *,
        limited_mode: bool = False,
        icon: QIcon | None = None,
    ) -> None:
        super().__init__()
        self.settings = settings
        self.logger = logger
        self.gate = gate
        self.response = response
        self.monitor = monitor
        self.limited_mode = limited_mode
        self._findings_today = 0
        self._last_event = "Started"
        self._force_quit = False
        self._unlock_dialog_open = False

        self.setWindowTitle("KeyHunt for Windows")
        self.resize(980, 640)
        if icon is not None and not icon.isNull():
            self.setWindowIcon(icon)

        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)

        self.sidebar = QListWidget()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(180)
        self.sidebar.addItems(["Dashboard", "Devices", "Scan", "Events", "Settings", "About"])

        self.stack = QStackedWidget()
        self.dashboard_page = DashboardPage(limited_mode=limited_mode)
        self.devices_page = DevicesPage()
        self.scan_page = ScanPage(settings, logger)
        self.events_page = EventsPage(settings.log_path)
        self.settings_page = SettingsPage(settings)
        self.about_page = AboutPage()

        for page in (
            self.dashboard_page,
            self.devices_page,
            self.scan_page,
            self.events_page,
            self.settings_page,
            self.about_page,
        ):
            self.stack.addWidget(page)

        self.sidebar.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.sidebar.setCurrentRow(0)

        root.addWidget(self.sidebar)
        root.addWidget(self.stack, stretch=1)
        self.setCentralWidget(central)

        # Connect worker callbacks -> Qt signals
        self.monitor.on_finding = lambda f: self.finding_signal.emit(f)
        self.monitor.on_devices_changed = lambda: self.devices_changed_signal.emit()
        self.monitor.on_drive_arrived = lambda: self.drive_arrived_signal.emit()
        self.response.on_state_changed = lambda: self.state_changed_signal.emit()

        self.finding_signal.connect(self._on_finding)
        self.devices_changed_signal.connect(self._refresh_devices)
        self.state_changed_signal.connect(self._refresh_dashboard)
        self.drive_arrived_signal.connect(self._on_drive_arrived)

        self.dashboard_page.toggle_protection_requested.connect(self._on_toggle_protection)
        self.devices_page.trust_requested.connect(self._on_trust_device)
        self.devices_page.block_requested.connect(self._on_block_device)
        self.devices_page.forget_requested.connect(self._on_forget_device)
        self.devices_page.refresh_requested.connect(self._refresh_devices)
        self.settings_page.settings_saved.connect(self._on_settings_saved)

        self.tray = KeyHuntTray(icon=icon, parent=self)
        self.tray.show_requested.connect(self._show_from_tray)
        self.tray.pause_toggled.connect(lambda p: self._on_toggle_protection(not p))
        self.tray.quit_requested.connect(self.quit_application)
        self.tray.show()

        self._refresh_devices()
        self._refresh_dashboard()

    def _on_finding(self, finding: Finding) -> None:
        self._findings_today += 1
        self._last_event = f"{finding.kind}: {finding.detail}"
        self.events_page.reload_from_disk()
        self._refresh_dashboard()
        if self.response.has_any_paranoid_lock() and not self._unlock_dialog_open:
            self._unlock_dialog_open = True
            dlg = ParanoidUnlockDialog(self.response, parent=self)
            dlg.exec()
            self._unlock_dialog_open = False
            self._refresh_dashboard()

    def _refresh_devices(self) -> None:
        self.gate.scan_devices()
        self.devices_page.set_devices(self.gate.list_views())

    def _refresh_dashboard(self) -> None:
        paused = self.response.paused
        if paused:
            status = "PAUSED"
        elif self.response.has_any_lock():
            status = "LOCKED"
        else:
            status = "PROTECTED"
        self.tray.action_pause.setChecked(paused)
        self.dashboard_page.update_status(
            status_text=status,
            mode=self.settings.protection_mode,
            findings_today=self._findings_today,
            last_event=self._last_event,
            paused=paused,
        )

    def _on_toggle_protection(self, enabled: bool) -> None:
        self.response.set_paused(not enabled)
        self._refresh_dashboard()

    def _on_trust_device(self, vid: str, pid: str, name: str) -> None:
        self.gate.trust_device(vid, pid, name)
        self._refresh_devices()
        self.events_page.reload_from_disk()

    def _on_block_device(self, vid: str, pid: str, name: str) -> None:
        self.gate.block_device(vid, pid, name)
        self._refresh_devices()
        self.events_page.reload_from_disk()

    def _on_forget_device(self, vid: str, pid: str) -> None:
        self.gate.forget_device(vid, pid)
        self._refresh_devices()

    def _on_settings_saved(self, new_settings: KeyHuntSettings) -> None:
        self.settings = new_settings
        self.response.settings = new_settings
        self.monitor.update_settings(new_settings)
        self._refresh_dashboard()

    def _on_drive_arrived(self) -> None:
        self.scan_page.refresh_drives()
        if self.settings.scan_on_mount:
            drives = list_removable_drives()
            if drives:
                self.sidebar.setCurrentRow(2)
                self.scan_page.start_scan(drives[-1])

    def _show_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit_application(self) -> None:
        self._force_quit = True
        self.monitor.stop()
        self.tray.hide()
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        if self._force_quit:
            event.accept()
        else:
            event.ignore()
            self.hide()
            self.tray.showMessage(
                "KeyHunt",
                "KeyHunt is still running in the system tray.",
                self.tray.MessageIcon.Information,
                2000,
            )
