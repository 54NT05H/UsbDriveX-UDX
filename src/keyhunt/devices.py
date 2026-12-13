"""Linux evdev keyboard discovery and stable device identity."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Iterable

VIRTUAL_DEVICE_PREFIX = "keyhunt-demo"

# Standard Linux input event codes (mirrors linux/input-event-codes.h)
EV_KEY = 0x01
KEY_A = 30
KEY_ENTER = 28
KEY_SPACE = 57
REQUIRED_KEYBOARD_KEYS = frozenset({KEY_A, KEY_ENTER, KEY_SPACE})


@dataclass(frozen=True)
class DeviceIdentity:
    """Stable identity for a discovered keyboard device."""

    vendor_id: str
    product_id: str
    name: str
    phys: str
    event_path: str

    @property
    def usb_id(self) -> str:
        return f"{self.vendor_id}:{self.product_id}"

    @property
    def stable_key(self) -> str:
        return f"{self.vendor_id}:{self.product_id}:{self.phys or self.event_path}"

    def to_dict(self) -> dict[str, str]:
        return {
            "vendor_id": self.vendor_id,
            "product_id": self.product_id,
            "name": self.name,
            "phys": self.phys,
            "event_path": self.event_path,
        }


@dataclass
class DiscoveredDevice:
    """Pairs a DeviceIdentity with its underlying evdev (or fake) handle."""

    identity: DeviceIdentity
    handle: Any

    @property
    def stable_key(self) -> str:
        return self.identity.stable_key

    def grab(self) -> None:
        if hasattr(self.handle, "grab"):
            self.handle.grab()

    def ungrab(self) -> None:
        if hasattr(self.handle, "ungrab"):
            self.handle.ungrab()

    def close(self) -> None:
        if hasattr(self.handle, "close"):
            self.handle.close()

    def to_dict(self) -> dict[str, str]:
        return self.identity.to_dict()


def is_virtual_keyhunt_device(name: str) -> bool:
    """Return True if the device name belongs to keyhunt's own virtual demo device."""
    return name.startswith(VIRTUAL_DEVICE_PREFIX)


def is_keyboard_capabilities(capabilities: dict[int, Iterable[int]]) -> bool:
    """Return True if capabilities advertise EV_KEY with KEY_A, KEY_ENTER, and KEY_SPACE."""
    keys = capabilities.get(EV_KEY)
    if keys is None:
        return False
    key_set = set(keys)
    return REQUIRED_KEYBOARD_KEYS.issubset(key_set)


def build_identity(dev: Any) -> DeviceIdentity:
    """Extract a normalized DeviceIdentity from an evdev.InputDevice or compatible object."""
    info = getattr(dev, "info", None)
    vendor = getattr(info, "vendor", 0) if info is not None else 0
    product = getattr(info, "product", 0) if info is not None else 0
    name = str(getattr(dev, "name", "") or "")
    phys = str(getattr(dev, "phys", "") or "")
    path = str(getattr(dev, "path", "") or getattr(dev, "event_path", ""))
    return DeviceIdentity(
        vendor_id=f"{int(vendor) & 0xFFFF:04x}",
        product_id=f"{int(product) & 0xFFFF:04x}",
        name=name,
        phys=phys,
        event_path=path,
    )


def discover_keyboards(
    device_factory: Callable[[], Iterable[Any]] | None = None,
) -> list[DiscoveredDevice]:
    """Enumerate /dev/input/event* and return non-virtual keyboard devices."""
    if device_factory is None:
        try:
            import evdev  # type: ignore[import-not-found]
        except ImportError:
            return []

        raw_devices: list[Any] = []
        for path in evdev.list_devices():
            try:
                raw_devices.append(evdev.InputDevice(path))
            except OSError:
                continue
    else:
        raw_devices = list(device_factory())

    keyboards: list[DiscoveredDevice] = []
    for dev in raw_devices:
        name = str(getattr(dev, "name", "") or "")
        if is_virtual_keyhunt_device(name):
            if hasattr(dev, "close") and device_factory is None:
                dev.close()
            continue
        caps_fn = getattr(dev, "capabilities", None)
        caps = caps_fn() if callable(caps_fn) else {}
        if not is_keyboard_capabilities(caps):
            if hasattr(dev, "close") and device_factory is None:
                dev.close()
            continue
        identity = build_identity(dev)
        keyboards.append(DiscoveredDevice(identity=identity, handle=dev))
    return keyboards
