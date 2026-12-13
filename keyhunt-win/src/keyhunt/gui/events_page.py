"""Events page: live filterable view of the JSONL log without deleting log files."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)


class EventsPage(QWidget):
    def __init__(self, log_path: str | Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.log_path = Path(log_path)
        self._records: list[dict] = []

        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        self.filter_input = QLineEdit()
        self.filter_input.setPlaceholderText("Filter events (type, device, detail)...")
        self.filter_input.textChanged.connect(self._render_table)

        self.refresh_btn = QPushButton("Reload Log")
        self.clear_btn = QPushButton("Clear View")
        self.open_folder_btn = QPushButton("Open Log Folder")

        self.refresh_btn.clicked.connect(self.reload_from_disk)
        self.clear_btn.clicked.connect(self.clear_view)
        self.open_folder_btn.clicked.connect(self._open_log_folder)

        top.addWidget(QLabel("Filter:"))
        top.addWidget(self.filter_input, stretch=1)
        top.addWidget(self.refresh_btn)
        top.addWidget(self.clear_btn)
        top.addWidget(self.open_folder_btn)
        layout.addLayout(top)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Timestamp (UTC)", "Event", "Identity", "Detail"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table)

        self.reload_from_disk()

    def reload_from_disk(self) -> None:
        self._records.clear()
        if self.log_path.exists():
            for line in self.log_path.read_text(encoding="utf-8").splitlines()[-500:]:
                try:
                    self._records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        self._render_table()

    def clear_view(self) -> None:
        self._records.clear()
        self.table.setRowCount(0)

    def _render_table(self) -> None:
        query = self.filter_input.text().strip().lower()
        filtered = [
            r for r in self._records
            if not query
            or query in str(r.get("event_type", "")).lower()
            or query in str(r.get("identity", "")).lower()
            or query in str(r.get("detail", "")).lower()
        ]
        self.table.setRowCount(len(filtered))
        for row, r in enumerate(reversed(filtered)):
            self.table.setItem(row, 0, QTableWidgetItem(str(r.get("timestamp", ""))))
            self.table.setItem(row, 1, QTableWidgetItem(str(r.get("event_type", ""))))
            self.table.setItem(row, 2, QTableWidgetItem(str(r.get("identity", ""))))
            self.table.setItem(row, 3, QTableWidgetItem(str(r.get("detail", ""))))

    def _open_log_folder(self) -> None:
        folder = self.log_path.parent
        folder.mkdir(parents=True, exist_ok=True)
        if os.name == "nt":
            os.startfile(str(folder))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(folder)])
