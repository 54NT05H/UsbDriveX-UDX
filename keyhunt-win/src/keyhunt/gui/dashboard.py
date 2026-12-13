"""Dashboard page showing protection status, mode, findings count, and emergency hotkey."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class DashboardPage(QWidget):
    toggle_protection_requested = Signal(bool)

    def __init__(self, limited_mode: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._protection_on = True
        self._limited_mode = limited_mode

        layout = QVBoxLayout(self)
        layout.setSpacing(14)

        self.banner = QLabel("PROTECTED")
        self.banner.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.banner.setStyleSheet(
            "background-color: #166534; color: #ffffff; font-size: 20pt; "
            "font-weight: bold; padding: 18px; border-radius: 8px;"
        )
        layout.addWidget(self.banner)

        if limited_mode:
            lim = QLabel(
                "Running in LIMITED MODE (not elevated as Administrator): "
                "monitoring and USB scanning are active, but device blocking is disabled."
            )
            lim.setWordWrap(True)
            lim.setStyleSheet(
                "background-color: #92400e; color: #ffffff; padding: 10px; border-radius: 6px;"
            )
            layout.addWidget(lim)

        controls = QHBoxLayout()
        self.toggle_btn = QPushButton("Pause Protection")
        self.toggle_btn.clicked.connect(self._on_toggle)
        controls.addWidget(self.toggle_btn)
        controls.addStretch()
        layout.addLayout(controls)

        card = QFrame()
        card_layout = QVBoxLayout(card)
        self.mode_label = QLabel("Current Mode: normal")
        self.findings_label = QLabel("Findings Today: 0")
        self.last_event_label = QLabel("Last Event: None")
        self.last_event_label.setWordWrap(True)
        card_layout.addWidget(self.mode_label)
        card_layout.addWidget(self.findings_label)
        card_layout.addWidget(self.last_event_label)
        layout.addWidget(card)

        hotkey_lbl = QLabel(
            "Emergency Unlock Hotkey: Ctrl+Alt+Shift+K  "
            "(immediately releases all locks and pauses protection)"
        )
        hotkey_lbl.setWordWrap(True)
        hotkey_lbl.setStyleSheet("padding: 10px; border: 1px dashed #64748b; border-radius: 6px;")
        layout.addWidget(hotkey_lbl)
        layout.addStretch()

    def _on_toggle(self) -> None:
        self._protection_on = not self._protection_on
        self.toggle_protection_requested.emit(self._protection_on)

    def update_status(
        self,
        *,
        status_text: str,
        mode: str,
        findings_today: int,
        last_event: str,
        paused: bool,
    ) -> None:
        self._protection_on = not paused
        self.toggle_btn.setText("Resume Protection" if paused else "Pause Protection")
        self.mode_label.setText(f"Current Mode: {mode}")
        self.findings_label.setText(f"Findings Today: {findings_today}")
        self.last_event_label.setText(f"Last Event: {last_event}")

        color = "#166534"  # green Protected
        if status_text == "LOCKED":
            color = "#991b1b"
        elif status_text == "PAUSED":
            color = "#b45309"
        self.banner.setText(status_text)
        self.banner.setStyleSheet(
            f"background-color: {color}; color: #ffffff; font-size: 20pt; "
            "font-weight: bold; padding: 18px; border-radius: 8px;"
        )
