"""Win32 Raw Input keyboard enumeration and identity extraction."""

from __future__ import annotations

import ctypes
import os
import re
from dataclasses import dataclass
from typing import Callable, Iterable

from keyhunt.core.winapi import (
    IS_WINDOWS,
    RAWINPUTDEVICELIST,
    RIDI_DEVICENAME,
    RIM_TYPEKEYBOARD,
)

DEMO_DEVICE_PREFIX = "KeyHunt-Demo"
_VID_PID_RE = re.compile(r"VID_([0-9A-Fa-f]{4})&PID_([0-9A-Fa-f]{4})")


@dataclass(frozen=True)
class KeyboardDevice:
    """Identity of a Windows Raw Input keyboard device."""

    handle: int
    vendor_id: str
    product_id: str
    name: str
    raw_path: str = ""
    is_demo: bool = False

    @property
    def usb_id(self) -> str:
        return f"{self.vendor_id}:{self.product_id}"

    @property
    def device_id(self) -> str:
        return f"{self.vendor_id}:{self.product_id}:{self.handle}"


def is_demo_device_name(name: str) -> bool:
    return name.startswith(DEMO_DEVICE_PREFIX)


def parse_vid_pid_from_path(raw_path: str) -> tuple[str, str]:
    """Extract (vendor_id, product_id) from a Win32 Raw Input device path."""
    m = _VID_PID_RE.search(raw_path)
    if m:
        return m.group(1).lower(), m.group(2).lower()
    return "0000", "0000"


def enumerate_raw_keyboards() -> list[KeyboardDevice]:
    """Enumerate all RIM_TYPEKEYBOARD devices via Win32 GetRawInputDeviceList."""
    if not IS_WINDOWS or os.name != "nt":
        return []
    from keyhunt.core.winapi import user32

    count = ctypes.c_uint(0)
    struct_size = ctypes.sizeof(RAWINPUTDEVICELIST)
    user32.GetRawInputDeviceList(None, ctypes.byref(count), struct_size)
    if count.value == 0:
        return []

    arr = (RAWINPUTDEVICELIST * count.value)()
    actual = user32.GetRawInputDeviceList(arr, ctypes.byref(count), struct_size)
    if actual == 0xFFFFFFFF:
        return []

    devices: list[KeyboardDevice] = []
    for item in arr[:actual]:
        if item.dwType != RIM_TYPEKEYBOARD:
            continue
        char_count = ctypes.c_uint(0)
        user32.GetRawInputDeviceInfoW(
            item.hDevice, RIDI_DEVICENAME, None, ctypes.byref(char_count)
        )
        raw_path = ""
        if char_count.value > 0:
            buf = ctypes.create_unicode_buffer(char_count.value + 1)
            res = user32.GetRawInputDeviceInfoW(
                item.hDevice, RIDI_DEVICENAME, buf, ctypes.byref(char_count)
            )
            if res != 0xFFFFFFFF:
                raw_path = buf.value

        vid, pid = parse_vid_pid_from_path(raw_path)
        name = f"HID Keyboard ({vid}:{pid})"
        if vid == "0000" and pid == "0000":
            name = "Standard/PS2 or Virtual Keyboard"
        if is_demo_device_name(name):
            continue
        devices.append(
            KeyboardDevice(
                handle=int(item.hDevice or 0),
                vendor_id=vid,
                product_id=pid,
                name=name,
                raw_path=raw_path,
            )
        )
    return devices


def filter_non_demo_keyboards(
    enumerator: Callable[[], Iterable[KeyboardDevice]] | None = None,
) -> list[KeyboardDevice]:
    """Return non-demo keyboard devices from the given enumerator (or Win32)."""
    source = enumerator() if enumerator is not None else enumerate_raw_keyboards()
    return [d for d in source if not d.is_demo and not is_demo_device_name(d.name)]
