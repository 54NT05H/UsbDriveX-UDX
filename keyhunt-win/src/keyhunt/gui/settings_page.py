"""Settings page with validation, defaults reset, and password change."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from keyhunt.core.config import (
    VALID_MODES,
    ConfigError,
    KeyHuntSettings,
    hash_password,
    save_settings,
    validate_settings_dict,
)


class SettingsPage(QWidget):
    settings_saved = Signal(object)

    def __init__(self, settings: KeyHuntSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.settings = settings

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.mode_combo = QComboBox()
        self.mode_combo.addItems(list(VALID_MODES))

        self.block_sec = QDoubleSpinBox()
        self.block_sec.setRange(1.0, 3600.0)

        self.fast_mean_ms = QDoubleSpinBox()
        self.fast_mean_ms.setRange(1.0, 500.0)

        self.max_cv = QDoubleSpinBox()
        self.max_cv.setRange(0.0, 2.0)
        self.max_cv.setSingleStep(0.05)

        self.max_rate = QSpinBox()
        self.max_rate.setRange(1, 500)

        self.window_size = QSpinBox()
        self.window_size.setRange(2, 100)

        self.blacklist_edit = QLineEdit()
        self.allowlist_edit = QLineEdit()

        self.scan_on_mount = QCheckBox("Automatically scan removable USB drives on mount")
        self.scan_max_mb = QSpinBox()
        self.scan_max_mb.setRange(1, 2048)

        form.addRow("Protection Mode:", self.mode_combo)
        form.addRow("Normal Block Seconds:", self.block_sec)
        form.addRow("Fast Mean Gap (ms):", self.fast_mean_ms)
        form.addRow("Max Timing CV:", self.max_cv)
        form.addRow("Max Key-Downs / sec:", self.max_rate)
        form.addRow("Sliding Window Size:", self.window_size)
        form.addRow("Window Blacklist (comma-sep):", self.blacklist_edit)
        form.addRow("Autotype Allowlist (comma-sep):", self.allowlist_edit)
        form.addRow("", self.scan_on_mount)
        form.addRow("Max Scan File Size (MB):", self.scan_max_mb)
        layout.addLayout(form)

        btns = QHBoxLayout()
        self.pw_btn = QPushButton("Change Unlock Password")
        self.reset_btn = QPushButton("Reset to Defaults")
        self.save_btn = QPushButton("Save Settings")

        self.pw_btn.clicked.connect(self._change_password)
        self.reset_btn.clicked.connect(self._reset_defaults)
        self.save_btn.clicked.connect(self._save)

        btns.addWidget(self.pw_btn)
        btns.addWidget(self.reset_btn)
        btns.addStretch()
        btns.addWidget(self.save_btn)
        layout.addLayout(btns)
        layout.addStretch()

        self._load_into_widgets(settings)

    def _load_into_widgets(self, s: KeyHuntSettings) -> None:
        self.mode_combo.setCurrentText(s.protection_mode)
        self.block_sec.setValue(s.block_seconds)
        self.fast_mean_ms.setValue(s.fast_mean_ms)
        self.max_cv.setValue(s.max_cv)
        self.max_rate.setValue(s.max_rate_per_sec)
        self.window_size.setValue(s.window_size)
        self.blacklist_edit.setText(", ".join(s.window_blacklist))
        self.allowlist_edit.setText(", ".join(s.autotype_allowlist))
        self.scan_on_mount.setChecked(s.scan_on_mount)
        self.scan_max_mb.setValue(s.scan_max_file_mb)

    def _reset_defaults(self) -> None:
        defaults = KeyHuntSettings()
        self._load_into_widgets(defaults)

    def _change_password(self) -> None:
        pw, ok = QInputDialog.getText(
            self,
            "Change Unlock Password",
            "Enter new unlock password for Paranoid mode:",
            QLineEdit.EchoMode.Password,
        )
        if not ok or not pw:
            return
        self.settings.unlock_password_hash = hash_password(pw)
        save_settings(self.settings)
        QMessageBox.information(self, "Password Updated", "Unlock password hash updated.")

    def _save(self) -> None:
        blacklist = [x.strip() for x in self.blacklist_edit.text().split(",") if x.strip()]
        allowlist = [x.strip() for x in self.allowlist_edit.text().split(",") if x.strip()]
        raw = {
            "protection_mode": self.mode_combo.currentText(),
            "block_seconds": self.block_sec.value(),
            "fast_mean_ms": self.fast_mean_ms.value(),
            "max_cv": self.max_cv.value(),
            "max_rate_per_sec": self.max_rate.value(),
            "window_size": self.window_size.value(),
            "window_blacklist": blacklist,
            "autotype_allowlist": allowlist,
            "trusted_devices": [
                {"vendor_id": d.vendor_id, "product_id": d.product_id, "name": d.name}
                for d in self.settings.trusted_devices
            ],
            "blocked_devices": [
                {"vendor_id": d.vendor_id, "product_id": d.product_id, "name": d.name}
                for d in self.settings.blocked_devices
            ],
            "scan_on_mount": self.scan_on_mount.isChecked(),
            "scan_max_file_mb": self.scan_max_mb.value(),
            "scan_rules_path": self.settings.scan_rules_path,
            "hash_blocklist_path": self.settings.hash_blocklist_path,
            "log_path": self.settings.log_path,
            "unlock_password_hash": self.settings.unlock_password_hash,
            "first_run_completed": self.settings.first_run_completed,
        }
        try:
            updated = validate_settings_dict(raw, settings_path=self.settings.settings_path)
        except ConfigError as exc:
            QMessageBox.warning(self, "Invalid Settings", str(exc))
            return
        save_settings(updated)
        self.settings = updated
        self.settings_saved.emit(updated)
        QMessageBox.information(self, "Settings Saved", "Configuration saved successfully.")
