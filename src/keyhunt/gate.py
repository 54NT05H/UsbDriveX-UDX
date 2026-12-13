"""Device Gate: USBGuard preferred path and evdev detection-and-grab fallback.

NOTE ON FALLBACK SECURITY BOUNDARY:
True pre-input blocking of rogue USB keyboards requires USBGuard
(`ImplicitPolicyTarget=block`). The evdev fallback path detects a newly
plugged keyboard and calls `dev.grab()` in userspace; because the kernel
registers the input device before userspace reacts, a few early keystrokes
may get through before the grab takes effect.
"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

from keyhunt.config import (
    AllowlistEntry,
    KeyhuntConfig,
    load_config,
    normalize_usb_id,
    save_config,
)
from keyhunt.devices import DiscoveredDevice, discover_keyboards
from keyhunt.logger import EventLogger


def is_usbguard_available() -> bool:
    """Return True if the usbguard CLI is installed."""
    return shutil.which("usbguard") is not None


def generate_usbguard_policy() -> str:
    """Run `usbguard generate-policy` and return the generated rules."""
    return subprocess.check_output(
        ["usbguard", "generate-policy"],
        text=True,
        stderr=subprocess.STDOUT,
    )


def approve_usbguard_device(device_id: str, permanent: bool = True) -> None:
    """Allow a blocked USBGuard device ID via `usbguard allow-device`."""
    cmd = ["usbguard", "allow-device", device_id]
    if permanent:
        cmd.append("-p")
    subprocess.check_call(cmd)


def approve_device_in_config(
    vendor_id: str,
    product_id: str,
    name: str = "",
    config_path: str | Path | None = None,
) -> KeyhuntConfig:
    """Add a vendor:product entry to the config allowlist and persist it."""
    vid = normalize_usb_id(vendor_id, "vendor_id")
    pid = normalize_usb_id(product_id, "product_id")
    cfg = load_config(config_path)
    if not cfg.is_allowlisted(vid, pid):
        cfg.allowlist.append(AllowlistEntry(vendor_id=vid, product_id=pid, name=name))
        save_config(cfg)
    return load_config(cfg.config_path)


def revoke_device_in_config(
    vendor_id: str,
    product_id: str,
    config_path: str | Path | None = None,
) -> tuple[KeyhuntConfig, bool]:
    """Remove a vendor:product entry from the config allowlist and persist it."""
    vid = normalize_usb_id(vendor_id, "vendor_id")
    pid = normalize_usb_id(product_id, "product_id")
    cfg = load_config(config_path)
    before = len(cfg.allowlist)
    cfg.allowlist = [
        e for e in cfg.allowlist if not (e.vendor_id == vid and e.product_id == pid)
    ]
    removed = len(cfg.allowlist) < before
    if removed:
        save_config(cfg)
    return load_config(cfg.config_path), removed


@dataclass
class GateScanResult:
    """Devices categorized by a single DeviceGate scan."""

    newly_approved: list[DiscoveredDevice] = field(default_factory=list)
    newly_unknown: list[DiscoveredDevice] = field(default_factory=list)
    removed_keys: list[str] = field(default_factory=list)


class DeviceGate:
    """Gates discovered keyboards against the allowlist before monitoring."""

    def __init__(
        self,
        config: KeyhuntConfig,
        logger: EventLogger,
        discover_fn: Callable[[], Iterable[DiscoveredDevice]] | None = None,
    ) -> None:
        self.config = config
        self.logger = logger
        self._discover_fn = discover_fn or discover_keyboards
        self._active_approved: dict[str, DiscoveredDevice] = {}
        self._pending_unknown: dict[str, DiscoveredDevice] = {}

    @property
    def approved_devices(self) -> dict[str, DiscoveredDevice]:
        return dict(self._active_approved)

    @property
    def unknown_devices(self) -> dict[str, DiscoveredDevice]:
        return dict(self._pending_unknown)

    def scan(self) -> GateScanResult:
        """Rescan keyboards, gate unknown ones via evdev.grab(), and return changes."""
        discovered = {dev.stable_key: dev for dev in self._discover_fn()}
        result = GateScanResult()

        # Detect removals
        for key in list(self._active_approved.keys()):
            if key not in discovered:
                dev = self._active_approved.pop(key)
                self.logger.log("DEVICE_REMOVED", device=dev, detail="approved device removed")
                result.removed_keys.append(key)

        for key in list(self._pending_unknown.keys()):
            if key not in discovered:
                dev = self._pending_unknown.pop(key)
                self.logger.log("DEVICE_REMOVED", device=dev, detail="unknown device removed")
                result.removed_keys.append(key)

        # Evaluate newly seen devices
        for key, dev in discovered.items():
            if key in self._active_approved or key in self._pending_unknown:
                continue
            ident = dev.identity
            if self.config.is_allowlisted(ident.vendor_id, ident.product_id):
                self._active_approved[key] = dev
                self.logger.log(
                    "DEVICE_ATTACHED",
                    device=dev,
                    detail=f"approved keyboard {ident.usb_id} attached",
                )
                result.newly_approved.append(dev)
            else:
                # Detection-and-grab fallback: grab immediately to block further keystrokes
                dev.grab()
                self._pending_unknown[key] = dev
                self.logger.log(
                    "UNKNOWN_DEVICE",
                    device=dev,
                    detail=f"unapproved keyboard {ident.usb_id} grabbed (evdev fallback)",
                )
                result.newly_unknown.append(dev)

        return result

    def reload_config(self, new_config: KeyhuntConfig) -> list[DiscoveredDevice]:
        """Apply a reloaded config and promote any newly allowlisted unknown devices."""
        self.config = new_config
        promoted: list[DiscoveredDevice] = []
        for key in list(self._pending_unknown.keys()):
            dev = self._pending_unknown[key]
            ident = dev.identity
            if self.config.is_allowlisted(ident.vendor_id, ident.product_id):
                self._pending_unknown.pop(key)
                dev.ungrab()
                self._active_approved[key] = dev
                self.logger.log(
                    "DEVICE_APPROVED",
                    device=dev,
                    detail=f"keyboard {ident.usb_id} approved and released to monitor",
                )
                promoted.append(dev)
        return promoted
