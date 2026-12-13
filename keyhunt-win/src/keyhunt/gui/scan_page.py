"""USB Drive Scan page with QThread worker, filters, cancellation, and CSV export."""

from __future__ import annotations

import csv
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QThread, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from keyhunt.core.config import KeyHuntSettings
from keyhunt.core.logger import EventLogger
from keyhunt.core.scanner import (
    DriveScanner,
    FileScanResult,
    ScanSummary,
    list_removable_drives,
)


class _ScanWorker(QObject):
    progress = Signal(int, str)
    result_ready = Signal(object)
    finished = Signal(object)

    def __init__(
        self,
        scanner: DriveScanner,
        target_dir: str,
        cancel_event: threading.Event,
    ) -> None:
        super().__init__()
        self.scanner = scanner
        self.target_dir = target_dir
        self.cancel_event = cancel_event

    def run(self) -> None:
        summary = self.scanner.scan_directory(
            self.target_dir,
            cancel_event=self.cancel_event,
            on_progress=lambda count, path: self.progress.emit(count, path),
            on_result=lambda res: self.result_ready.emit(res),
        )
        self.finished.emit(summary)


class ScanPage(QWidget):
    def __init__(
        self,
        settings: KeyHuntSettings,
        logger: EventLogger,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.settings = settings
        self.logger = logger
        self._all_results: list[FileScanResult] = []
        self._filter = "ALL"
        self._cancel_event: threading.Event | None = None
        self._thread: QThread | None = None
        self._worker: _ScanWorker | None = None

        layout = QVBoxLayout(self)

        disclaimer = QLabel(
            "Signature-based scan only: a CLEAN result does not mean a file is safe. "
            "Risky extensions (.exe, .bat, .ps1, etc.) are warnings, not verdicts."
        )
        disclaimer.setWordWrap(True)
        disclaimer.setStyleSheet("padding: 8px; border: 1px solid #64748b; border-radius: 5px;")
        layout.addWidget(disclaimer)

        top = QHBoxLayout()
        self.drive_combo = QComboBox()
        self.drive_combo.setEditable(True)
        self.refresh_drives()
        self.browse_btn = QPushButton("Browse Folder...")
        self.scan_btn = QPushButton("Scan")
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setEnabled(False)

        self.browse_btn.clicked.connect(self._browse_folder)
        self.scan_btn.clicked.connect(self.start_scan)
        self.cancel_btn.clicked.connect(self.cancel_scan)

        top.addWidget(QLabel("Target:"))
        top.addWidget(self.drive_combo, stretch=1)
        top.addWidget(self.browse_btn)
        top.addWidget(self.scan_btn)
        top.addWidget(self.cancel_btn)
        layout.addLayout(top)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setVisible(False)
        self.status_lbl = QLabel("Ready.")
        layout.addWidget(self.progress_bar)
        layout.addWidget(self.status_lbl)

        filters = QHBoxLayout()
        self.btn_all = QPushButton("All")
        self.btn_susp = QPushButton("Suspicious")
        self.btn_match = QPushButton("Matched")
        self.export_btn = QPushButton("Export CSV")

        self.btn_all.clicked.connect(lambda: self._set_filter("ALL"))
        self.btn_susp.clicked.connect(lambda: self._set_filter("SUSPICIOUS"))
        self.btn_match.clicked.connect(lambda: self._set_filter("MATCHED"))
        self.export_btn.clicked.connect(self._export_csv)

        filters.addWidget(self.btn_all)
        filters.addWidget(self.btn_susp)
        filters.addWidget(self.btn_match)
        filters.addStretch()
        filters.addWidget(self.export_btn)
        layout.addLayout(filters)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Path", "Size (bytes)", "Verdict", "Matched Rules"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table)

    def refresh_drives(self) -> None:
        current = self.drive_combo.currentText()
        self.drive_combo.clear()
        drives = list_removable_drives()
        for d in drives:
            self.drive_combo.addItem(d)
        if current and current not in drives:
            self.drive_combo.setCurrentText(current)

    def _browse_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Select Folder or Drive to Scan")
        if folder:
            self.drive_combo.setCurrentText(folder)

    def start_scan(self, target_override: str | None = None) -> None:
        target = target_override or self.drive_combo.currentText().strip()
        if not target or not Path(target).exists():
            self.status_lbl.setText("Select a valid removable drive or folder.")
            return
        if self._thread is not None and self._thread.isRunning():
            return

        self._all_results.clear()
        self.table.setRowCount(0)
        self._cancel_event = threading.Event()
        scanner = DriveScanner(
            rules_path=self.settings.scan_rules_path,
            blocklist_path=self.settings.hash_blocklist_path,
            max_file_mb=self.settings.scan_max_file_mb,
            logger=self.logger,
        )
        self._thread = QThread(self)
        self._worker = _ScanWorker(scanner, target, self._cancel_event)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._on_progress)
        self._worker.result_ready.connect(self._on_result)
        self._worker.finished.connect(self._on_finished)
        self._worker.finished.connect(self._thread.quit)

        self.scan_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.progress_bar.setVisible(True)
        self.status_lbl.setText(f"Scanning {target}...")
        self._thread.start()

    def cancel_scan(self) -> None:
        if self._cancel_event:
            self._cancel_event.set()
            self.status_lbl.setText("Cancelling scan...")

    def _on_progress(self, count: int, path: str) -> None:
        self.status_lbl.setText(f"Scanned {count} items: {path}")

    def _on_result(self, res: FileScanResult) -> None:
        self._all_results.append(res)
        if self._matches_filter(res):
            self._append_row(res)

    def _on_finished(self, summary: ScanSummary) -> None:
        self.scan_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.progress_bar.setVisible(False)
        state = "Cancelled" if summary.cancelled else "Complete"
        self.status_lbl.setText(
            f"Scan {state}: {summary.total_scanned} scanned, "
            f"{summary.matched_count} matched, {summary.suspicious_count} suspicious, "
            f"{summary.skipped_count} skipped."
        )

    def _matches_filter(self, res: FileScanResult) -> bool:
        if self._filter == "ALL":
            return True
        return res.verdict == self._filter

    def _set_filter(self, mode: str) -> None:
        self._filter = mode
        self.table.setRowCount(0)
        for res in self._all_results:
            if self._matches_filter(res):
                self._append_row(res)

    def _append_row(self, res: FileScanResult) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem(res.path))
        self.table.setItem(row, 1, QTableWidgetItem(str(res.size)))
        self.table.setItem(row, 2, QTableWidgetItem(res.verdict))
        rules_text = ", ".join(res.matched_rules)
        if not rules_text and res.risky_extension:
            rules_text = f"risky extension ({res.extension})"
        self.table.setItem(row, 3, QTableWidgetItem(rules_text))

    def _export_csv(self) -> None:
        out_path, _ = QFileDialog.getSaveFileName(
            self, "Export Scan Results", "keyhunt_scan.csv", "CSV Files (*.csv)"
        )
        if not out_path:
            return
        self.export_to_csv_file(out_path)

    def export_to_csv_file(self, out_path: str | Path) -> None:
        with Path(out_path).open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(["path", "size", "sha256", "extension", "verdict", "matched_rules"])
            for r in self._all_results:
                writer.writerow(
                    [r.path, r.size, r.sha256, r.extension, r.verdict, ";".join(r.matched_rules)]
                )
