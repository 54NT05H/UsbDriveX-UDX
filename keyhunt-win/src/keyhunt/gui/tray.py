"""System tray icon with Show, Pause protection, and Quit actions."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QMenu, QStyle, QSystemTrayIcon, QWidget


class KeyHuntTray(QSystemTrayIcon):
    show_requested = Signal()
    pause_toggled = Signal(bool)
    quit_requested = Signal()

    def __init__(self, icon: QIcon | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        if icon is not None and not icon.isNull():
            self.setIcon(icon)
        elif parent is not None:
            self.setIcon(parent.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon))

        self.setToolTip("KeyHunt for Windows")
        menu = QMenu(parent)

        self.action_show = QAction("Show", menu)
        self.action_pause = QAction("Pause Protection", menu)
        self.action_pause.setCheckable(True)
        self.action_quit = QAction("Quit", menu)

        self.action_show.triggered.connect(self.show_requested.emit)
        self.action_pause.triggered.connect(self.pause_toggled.emit)
        self.action_quit.triggered.connect(self.quit_requested.emit)

        menu.addAction(self.action_show)
        menu.addAction(self.action_pause)
        menu.addSeparator()
        menu.addAction(self.action_quit)
        self.setContextMenu(menu)
        self.activated.connect(self._on_activated)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self.show_requested.emit()
