"""Devices page: connected keyboards table and manual Trust / Block / Forget actions."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from keyhunt.core.gate import GatedDeviceView


class DevicesPage(QWidget):
    trust_requested = Signal(str, str, str)
    block_requested = Signal(str, str, str)
    forget_requested = Signal(str, str)
    refresh_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._views: list[GatedDeviceView] = []

        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel(
                "Connected Keyboards (manual approval required; unknown devices are yellow):"
            )
        )

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Device Name", "Vendor:Product", "Status"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table)

        btns = QHBoxLayout()
        self.trust_btn = QPushButton("Trust")
        self.block_btn = QPushButton("Block")
        self.forget_btn = QPushButton("Forget")
        self.refresh_btn = QPushButton("Refresh")

        self.trust_btn.clicked.connect(self._on_trust)
        self.block_btn.clicked.connect(self._on_block)
        self.forget_btn.clicked.connect(self._on_forget)
        self.refresh_btn.clicked.connect(self.refresh_requested.emit)

        btns.addWidget(self.trust_btn)
        btns.addWidget(self.block_btn)
        btns.addWidget(self.forget_btn)
        btns.addStretch()
        btns.addWidget(self.refresh_btn)
        layout.addLayout(btns)

    def set_devices(self, views: list[GatedDeviceView]) -> None:
        self._views = views
        self.table.setRowCount(len(views))
        for row, view in enumerate(views):
            d = view.device
            items = [
                QTableWidgetItem(d.name),
                QTableWidgetItem(d.usb_id),
                QTableWidgetItem(view.status),
            ]
            for col, item in enumerate(items):
                if view.status == "Unknown":
                    item.setBackground(QColor("#eab308"))
                    item.setForeground(QColor("#111827"))
                self.table.setItem(row, col, item)

    def _selected_view(self) -> GatedDeviceView | None:
        row = self.table.currentRow()
        if 0 <= row < len(self._views):
            return self._views[row]
        return None

    def _on_trust(self) -> None:
        v = self._selected_view()
        if v:
            self.trust_requested.emit(v.device.vendor_id, v.device.product_id, v.device.name)

    def _on_block(self) -> None:
        v = self._selected_view()
        if v:
            self.block_requested.emit(v.device.vendor_id, v.device.product_id, v.device.name)

    def _on_forget(self) -> None:
        v = self._selected_view()
        if v:
            self.forget_requested.emit(v.device.vendor_id, v.device.product_id)
