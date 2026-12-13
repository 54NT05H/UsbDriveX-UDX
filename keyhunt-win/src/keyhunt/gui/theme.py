"""Light and dark themes following the Windows system preference."""

from __future__ import annotations

import os
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication


def is_windows_dark_mode() -> bool:
    """Detect Windows dark mode via Qt styleHints or registry."""
    app = QApplication.instance()
    if app is not None:
        try:
            scheme = app.styleHints().colorScheme()
            if scheme == Qt.ColorScheme.Dark:
                return True
            if scheme == Qt.ColorScheme.Light:
                return False
        except Exception:
            pass
    if os.name == "nt":
        try:
            import winreg

            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            )
            val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return int(val) == 0
        except Exception:
            pass
    return False


DARK_STYLESHEET = """
QMainWindow, QWidget { background-color: #181a1f; color: #e6e8ec; font-family: "Segoe UI"; font-size: 10pt; }
QListWidget#Sidebar { background-color: #111317; border: none; padding: 8px; }
QListWidget#Sidebar::item { padding: 10px 12px; border-radius: 6px; margin-bottom: 4px; }
QListWidget#Sidebar::item:selected { background-color: #2b5ce7; color: #ffffff; }
QPushButton { background-color: #2a2e37; border: 1px solid #3c424f; padding: 6px 14px; border-radius: 5px; }
QPushButton:hover { background-color: #353a45; }
QTableWidget { background-color: #1e2128; gridline-color: #2e333d; border: 1px solid #2e333d; }
QHeaderView::section { background-color: #232730; padding: 6px; border: none; font-weight: bold; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit {
    background-color: #232730; border: 1px solid #3c424f; padding: 5px; border-radius: 4px;
}
"""

LIGHT_STYLESHEET = """
QMainWindow, QWidget { background-color: #f5f6f8; color: #1a1d21; font-family: "Segoe UI"; font-size: 10pt; }
QListWidget#Sidebar { background-color: #e9ecf1; border: none; padding: 8px; }
QListWidget#Sidebar::item { padding: 10px 12px; border-radius: 6px; margin-bottom: 4px; }
QListWidget#Sidebar::item:selected { background-color: #2563eb; color: #ffffff; }
QPushButton { background-color: #ffffff; border: 1px solid #cbd5e1; padding: 6px 14px; border-radius: 5px; }
QPushButton:hover { background-color: #f1f5f9; }
QTableWidget { background-color: #ffffff; gridline-color: #e2e8f0; border: 1px solid #cbd5e1; }
QHeaderView::section { background-color: #f1f5f9; padding: 6px; border: none; font-weight: bold; }
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit {
    background-color: #ffffff; border: 1px solid #cbd5e1; padding: 5px; border-radius: 4px;
}
"""


def apply_system_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    app.setStyleSheet(DARK_STYLESHEET if is_windows_dark_mode() else LIGHT_STYLESHEET)
