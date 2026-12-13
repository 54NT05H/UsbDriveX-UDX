"""Modal dialogs: Paranoid Unlock dialog and First-Run Wizard."""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from keyhunt.core.config import KeyHuntSettings, hash_password, save_settings
from keyhunt.core.response import ResponseEngine


class ParanoidUnlockDialog(QDialog):
    """Modal dialog requiring the unlock password with 30s cooldown after 3 failures."""

    def __init__(self, response: ResponseEngine, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.response = response
        self.setWindowTitle("KeyHunt - Paranoid Lock Active")
        self.setModal(True)
        self.setMinimumWidth(380)

        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Suspicious keystroke activity triggered Paranoid Lock.\n"
                "Enter your unlock password to release input (Emergency hotkey: Ctrl+Alt+Shift+K)."
            )
        )
        self.pw_input = QLineEdit()
        self.pw_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw_input.setPlaceholderText("Unlock password")
        layout.addWidget(self.pw_input)

        self.status_lbl = QLabel("")
        layout.addWidget(self.status_lbl)

        self.unlock_btn = QPushButton("Unlock")
        self.unlock_btn.clicked.connect(self._attempt_unlock)
        layout.addWidget(self.unlock_btn)

        self._cooldown_timer = QTimer(self)
        self._cooldown_timer.setInterval(1000)
        self._cooldown_timer.timeout.connect(self._refresh_cooldown)

    def _attempt_unlock(self) -> None:
        res = self.response.try_unlock(self.pw_input.text())
        if res.success:
            self._cooldown_timer.stop()
            self.accept()
            return
        self.pw_input.clear()
        self.status_lbl.setText(res.message)
        if res.cooldown_remaining > 0:
            self.unlock_btn.setEnabled(False)
            self._cooldown_timer.start()

    def _refresh_cooldown(self) -> None:
        res = self.response.try_unlock("")
        if res.cooldown_remaining <= 0:
            self._cooldown_timer.stop()
            self.unlock_btn.setEnabled(True)
            self.status_lbl.setText("Cooldown finished. Try again.")
        else:
            self.status_lbl.setText(f"Cooldown active: {res.cooldown_remaining:.0f}s remaining.")


class FirstRunWizard(QDialog):
    """First-run setup dialog: overview, optional admin elevation, unlock password, hotkey."""

    def __init__(
        self,
        settings: KeyHuntSettings,
        is_admin: bool,
        on_elevate_requested=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self._on_elevate = on_elevate_requested
        self.setWindowTitle("Welcome to KeyHunt for Windows")
        self.setModal(True)
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "<h3>Welcome to KeyHunt for Windows</h3>"
                "<p>KeyHunt monitors keyboard timing for automated keystroke injection "
                "and scans removable USB drives for known suspicious patterns.</p>"
                "<p><b>Emergency Unlock Hotkey:</b> <code>Ctrl+Alt+Shift+K</code> "
                "immediately releases all locks and pauses protection.</p>"
            )
        )

        if not is_admin:
            adm_lbl = QLabel(
                "Note: You are not running as Administrator. You can continue in "
                "admin-free limited mode (monitoring & scanning work; blocking is disabled) "
                "or relaunch elevated."
            )
            adm_lbl.setWordWrap(True)
            layout.addWidget(adm_lbl)
            elev_btn = QPushButton("Relaunch as Administrator")
            elev_btn.clicked.connect(self._relaunch)
            layout.addWidget(elev_btn)

        layout.addWidget(QLabel("Set an unlock password for Paranoid mode:"))
        self.pw_edit = QLineEdit()
        self.pw_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw_edit.setPlaceholderText("Enter unlock password (recommended)")
        layout.addWidget(self.pw_edit)

        self.err_lbl = QLabel("")
        layout.addWidget(self.err_lbl)

        btns = QHBoxLayout()
        finish_btn = QPushButton("Finish Setup")
        finish_btn.clicked.connect(self._finish)
        btns.addStretch()
        btns.addWidget(finish_btn)
        layout.addLayout(btns)

    def _relaunch(self) -> None:
        if self._on_elevate and self._on_elevate():
            self.reject()

    def _finish(self) -> None:
        pw = self.pw_edit.text()
        if pw:
            self.settings.unlock_password_hash = hash_password(pw)
        self.settings.first_run_completed = True
        save_settings(self.settings)
        self.accept()
