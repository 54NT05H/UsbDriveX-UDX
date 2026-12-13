"""Focused-window WM_CLASS inspection with graceful Wayland/no-X11 degradation."""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable

from keyhunt.detector import Finding

_LOG = logging.getLogger(__name__)
_XPROP_CLASS_RE = re.compile(r'WM_CLASS\([^)]+\)\s*=\s*(.+)')


class WindowStatus(str, Enum):
    """Outcome of checking the currently focused window."""

    EXEMPT = "EXEMPT"
    FLAG = "FLAG"
    OK = "OK"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class WindowCheckResult:
    """Result from WindowDetector.check()."""

    status: WindowStatus
    wm_classes: tuple[str, ...] = ()
    finding: Finding | None = None


def parse_xprop_wm_class(output: str) -> tuple[str, ...]:
    """Parse WM_CLASS values from `xprop -id <wid> WM_CLASS` output."""
    match = _XPROP_CLASS_RE.search(output)
    if not match:
        return ()
    raw_items = match.group(1).split(",")
    classes: list[str] = []
    for item in raw_items:
        cleaned = item.strip().strip('"').strip("'").strip()
        if cleaned:
            classes.append(cleaned)
    return tuple(classes)


def query_x11_wm_class() -> tuple[str, ...] | None:
    """Return focused window WM_CLASS tuple via python-xlib or xdotool/xprop, or None if unavailable."""
    if not os.environ.get("DISPLAY"):
        return None

    # 1. Try python-xlib if installed
    try:
        from Xlib import display as xdisplay  # type: ignore[import-not-found]

        dpy = xdisplay.Display()
        try:
            focus = dpy.get_input_focus().focus
            if isinstance(focus, int) or focus is None:
                return ()
            wm_class = focus.get_wm_class()
            if wm_class:
                return tuple(c for c in wm_class if c)
            return ()
        finally:
            dpy.close()
    except Exception:
        pass

    # 2. Fallback to xdotool + xprop
    if shutil.which("xdotool") and shutil.which("xprop"):
        try:
            wid = subprocess.check_output(
                ["xdotool", "getwindowfocus"],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=1.0,
            ).strip()
            if not wid:
                return ()
            out = subprocess.check_output(
                ["xprop", "-id", wid, "WM_CLASS"],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=1.0,
            )
            return parse_xprop_wm_class(out)
        except Exception:
            return None

    return None


def is_x11_available() -> bool:
    """Return True if an X11 session appears reachable."""
    session_type = os.environ.get("XDG_SESSION_TYPE", "").lower()
    if session_type == "wayland" and not os.environ.get("DISPLAY"):
        return False
    if not os.environ.get("DISPLAY"):
        return False
    try:
        import Xlib.display  # type: ignore[import-not-found]  # noqa: F401
        return True
    except Exception:
        pass
    return bool(shutil.which("xdotool") and shutil.which("xprop"))


class WindowDetector:
    """Checks focused window WM_CLASS against autotype_allowlist and window_blacklist."""

    def __init__(
        self,
        window_blacklist: list[str] | None = None,
        autotype_allowlist: list[str] | None = None,
        wm_class_provider: Callable[[], tuple[str, ...] | None] | None = None,
        x11_available: bool | None = None,
    ) -> None:
        self.blacklist = {w.lower() for w in (window_blacklist or [])}
        self.allowlist = {w.lower() for w in (autotype_allowlist or [])}
        self._provider = wm_class_provider or query_x11_wm_class
        self.enabled = is_x11_available() if x11_available is None else x11_available
        if not self.enabled:
            _LOG.info("X11 session unavailable (Wayland or headless); window check disabled.")

    def check(self, timestamp: float, device: Any) -> WindowCheckResult:
        """Evaluate the focused window for a key-down event."""
        if not self.enabled:
            return WindowCheckResult(status=WindowStatus.UNKNOWN)

        classes = self._provider()
        if classes is None:
            return WindowCheckResult(status=WindowStatus.UNKNOWN)

        lowered = {c.lower() for c in classes}
        if lowered & self.allowlist:
            return WindowCheckResult(status=WindowStatus.EXEMPT, wm_classes=classes)

        matched_black = sorted(lowered & self.blacklist)
        if matched_black:
            finding = Finding(
                kind="WINDOW",
                detail=f"focused window WM_CLASS in blacklist: {','.join(matched_black)}",
                timestamp=timestamp,
                device=device,
            )
            return WindowCheckResult(
                status=WindowStatus.FLAG,
                wm_classes=classes,
                finding=finding,
            )

        return WindowCheckResult(status=WindowStatus.OK, wm_classes=classes)
