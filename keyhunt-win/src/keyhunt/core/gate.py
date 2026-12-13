"""Device Gate: user-mode suppression of unapproved keyboards via WH_KEYBOARD_LL."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Callable, Iterable

from keyhunt.core.config import DeviceEntry, KeyHuntSettings, save_settings
from keyhunt.core.devices import KeyboardDevice, filter_non_demo_keyboards
from keyhunt.core.logger import EventLogger


@dataclass(frozen=True)
class GatedDeviceView:
    device: KeyboardDevice
    status: str  # Trusted | Unknown | Blocked


class DeviceGate:
    """Tracks connected keyboards and gates unknown/blocked devices."""

    def __init__(
        self,
        settings: KeyHuntSettings,
        logger: EventLogger,
        enumerator: Callable[[], Iterable[KeyboardDevice]] | None = None,
    ) -> None:
        self.settings = settings
        self.logger = logger
        self._enumerator = enumerator
        self._lock = threading.Lock()
        self._connected: dict[str, KeyboardDevice] = {}
        self._suppressed_ids: set[str] = set()

    def scan_devices(self) -> list[KeyboardDevice]:
        """Refresh connected keyboards, log arrivals/removals, return newly unknown."""
        current = {
            d.device_id: d for d in filter_non_demo_keyboards(self._enumerator)
        }
        newly_unknown: list[KeyboardDevice] = []

        with self._lock:
            for dev_id in list(self._connected.keys()):
                if dev_id not in current:
                    self._connected.pop(dev_id)
                    self._suppressed_ids.discard(dev_id)
                    self.logger.log("DEVICE_REMOVED", identity=dev_id, detail="keyboard removed")

            for dev_id, dev in current.items():
                if dev_id in self._connected:
                    continue
                self._connected[dev_id] = dev
                if self.settings.is_trusted(dev.vendor_id, dev.product_id):
                    self._suppressed_ids.discard(dev_id)
                    self.logger.log(
                        "DEVICE_ATTACHED",
                        identity=dev.usb_id,
                        detail=f"trusted keyboard '{dev.name}' attached",
                    )
                elif self.settings.is_blocked(dev.vendor_id, dev.product_id):
                    self._suppressed_ids.add(dev_id)
                    self.logger.log(
                        "DEVICE_BLOCKED",
                        identity=dev.usb_id,
                        detail=f"blocked keyboard '{dev.name}' suppressed",
                    )
                else:
                    self._suppressed_ids.add(dev_id)
                    self.logger.log(
                        "UNKNOWN_DEVICE",
                        identity=dev.usb_id,
                        detail=f"unapproved keyboard '{dev.name}' suppressed awaiting decision",
                    )
                    newly_unknown.append(dev)
        return newly_unknown

    def is_device_suppressed(self, device_id: str) -> bool:
        with self._lock:
            return device_id in self._suppressed_ids

    def list_views(self) -> list[GatedDeviceView]:
        with self._lock:
            devs = list(self._connected.values())
        views: list[GatedDeviceView] = []
        for d in devs:
            if self.settings.is_trusted(d.vendor_id, d.product_id):
                status = "Trusted"
            elif self.settings.is_blocked(d.vendor_id, d.product_id):
                status = "Blocked"
            else:
                status = "Unknown"
            views.append(GatedDeviceView(device=d, status=status))
        return views

    def trust_device(self, vendor_id: str, product_id: str, name: str = "") -> None:
        vid, pid = vendor_id.lower(), product_id.lower()
        self.settings.blocked_devices = [
            d for d in self.settings.blocked_devices
            if not (d.vendor_id == vid and d.product_id == pid)
        ]
        if not self.settings.is_trusted(vid, pid):
            self.settings.trusted_devices.append(DeviceEntry(vid, pid, name))
        save_settings(self.settings)

        with self._lock:
            for dev_id, dev in self._connected.items():
                if dev.vendor_id == vid and dev.product_id == pid:
                    self._suppressed_ids.discard(dev_id)
        self.logger.log("DEVICE_TRUSTED", identity=f"{vid}:{pid}", detail=f"trusted '{name}'")

    def block_device(self, vendor_id: str, product_id: str, name: str = "") -> None:
        vid, pid = vendor_id.lower(), product_id.lower()
        self.settings.trusted_devices = [
            d for d in self.settings.trusted_devices
            if not (d.vendor_id == vid and d.product_id == pid)
        ]
        if not self.settings.is_blocked(vid, pid):
            self.settings.blocked_devices.append(DeviceEntry(vid, pid, name))
        save_settings(self.settings)

        with self._lock:
            for dev_id, dev in self._connected.items():
                if dev.vendor_id == vid and dev.product_id == pid:
                    self._suppressed_ids.add(dev_id)
        self.logger.log("DEVICE_BLOCKED", identity=f"{vid}:{pid}", detail=f"blocked '{name}'")

    def forget_device(self, vendor_id: str, product_id: str) -> None:
        vid, pid = vendor_id.lower(), product_id.lower()
        self.settings.trusted_devices = [
            d for d in self.settings.trusted_devices
            if not (d.vendor_id == vid and d.product_id == pid)
        ]
        self.settings.blocked_devices = [
            d for d in self.settings.blocked_devices
            if not (d.vendor_id == vid and d.product_id == pid)
        ]
        save_settings(self.settings)
        with self._lock:
            for dev_id, dev in self._connected.items():
                if dev.vendor_id == vid and dev.product_id == pid:
                    self._suppressed_ids.add(dev_id)
