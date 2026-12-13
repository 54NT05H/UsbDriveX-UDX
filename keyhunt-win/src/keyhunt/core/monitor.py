"""Low-level WH_KEYBOARD_LL hook thread, Raw Input attribution, and worker thread."""

from __future__ import annotations

import ctypes
import queue
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable

from keyhunt.core.config import KeyHuntSettings
from keyhunt.core.detectors import DeviceDetectors, Finding
from keyhunt.core.focus import FocusChecker, FocusStatus
from keyhunt.core.gate import DeviceGate
from keyhunt.core.logger import EventLogger
from keyhunt.core.response import ResponseEngine
from keyhunt.core.winapi import (
    DBT_DEVICEARRIVAL,
    DBT_DEVICEREMOVECOMPLETE,
    DBT_DEVNODES_CHANGED,
    HOOKPROC,
    HWND_MESSAGE,
    IS_WINDOWS,
    KBDLLHOOKSTRUCT,
    LLKHF_INJECTED,
    RAWINPUTDEVICE,
    RAWINPUTHEADER,
    RID_INPUT,
    RIDEV_INPUTSINK,
    RIM_TYPEKEYBOARD,
    VK_CONTROL,
    VK_K,
    VK_MENU,
    VK_SHIFT,
    WH_KEYBOARD_LL,
    WM_DEVICECHANGE,
    WM_INPUT,
    WM_KEYDOWN,
    WM_QUIT,
    WM_SYSKEYDOWN,
    WNDCLASSEXW,
    WNDPROC,
)


@dataclass(frozen=True)
class HookKeyEvent:
    timestamp: float
    device_id: str
    injected: bool = False


class KeyboardMonitor:
    """Runs WH_KEYBOARD_LL + Raw Input listener on a dedicated thread and processes events on a worker thread."""

    UNKNOWN_SOURCE_ID = "unknown-source"
    INJECTED_SOURCE_ID = "KeyHunt-Demo-Injected"

    def __init__(
        self,
        settings: KeyHuntSettings,
        logger: EventLogger,
        gate: DeviceGate,
        response: ResponseEngine,
        focus: FocusChecker,
        *,
        limited_mode: bool = False,
        on_finding: Callable[[Finding], None] | None = None,
        on_devices_changed: Callable[[], None] | None = None,
        on_drive_arrived: Callable[[], None] | None = None,
    ) -> None:
        self.settings = settings
        self.logger = logger
        self.gate = gate
        self.response = response
        self.focus = focus
        self.limited_mode = limited_mode
        self.on_finding = on_finding
        self.on_devices_changed = on_devices_changed
        self.on_drive_arrived = on_drive_arrived

        self.event_queue: queue.Queue[HookKeyEvent | None] = queue.Queue(maxsize=4096)
        self._detectors: dict[str, DeviceDetectors] = {}
        self._last_raw_handle: int = 0
        self._stop_event = threading.Event()
        self._hook_thread: threading.Thread | None = None
        self._worker_thread: threading.Thread | None = None
        self._hook_thread_id: int = 0
        self._hook_handle = None
        self._hook_proc_ref = None
        self._wnd_proc_ref = None

    def _get_detectors(self, device_id: str) -> DeviceDetectors:
        det = self._detectors.get(device_id)
        if det is None:
            det = DeviceDetectors(
                fast_mean_ms=self.settings.fast_mean_ms,
                max_cv=self.settings.max_cv,
                max_rate_per_sec=self.settings.max_rate_per_sec,
                window_size=self.settings.window_size,
            )
            self._detectors[device_id] = det
        return det

    def update_settings(self, settings: KeyHuntSettings) -> None:
        self.settings = settings
        self.focus.update_lists(settings.window_blacklist, settings.autotype_allowlist)
        self._detectors.clear()

    def process_key_event(self, ev: HookKeyEvent) -> list[Finding]:
        """Process a single queued key-down event (called on worker thread or tests)."""
        focus_res = self.focus.check(ev.timestamp, ev.device_id)
        findings: list[Finding] = []
        if focus_res.status == FocusStatus.FLAG and focus_res.finding is not None:
            findings.append(focus_res.finding)

        exempt = focus_res.status == FocusStatus.EXEMPT
        detectors = self._get_detectors(ev.device_id)
        findings.extend(
            detectors.evaluate(ev.timestamp, ev.device_id, exempt_speed_timing=exempt)
        )

        for finding in findings:
            self.response.handle_finding(finding)
            if self.on_finding:
                self.on_finding(finding)
        return findings

    def _resolve_source_id(self, injected: bool) -> str:
        if injected:
            return self.INJECTED_SOURCE_ID
        if self._last_raw_handle:
            for view in self.gate.list_views():
                if view.device.handle == self._last_raw_handle:
                    return view.device.device_id
        return self.UNKNOWN_SOURCE_ID

    def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                item = self.event_queue.get(timeout=0.25)
            except queue.Empty:
                self.response.tick()
                continue
            if item is None:
                break
            try:
                self.process_key_event(item)
            finally:
                self.event_queue.task_done()

    def _hook_loop(self) -> None:
        if not IS_WINDOWS:
            return
        from keyhunt.core.winapi import kernel32, user32

        self._hook_thread_id = int(kernel32.GetCurrentThreadId())
        hinst = kernel32.GetModuleHandleW(None)

        def wnd_proc(hwnd, msg, wparam, lparam):
            if msg == WM_INPUT:
                size = wintypes.UINT(0)
                hdr_size = ctypes.sizeof(RAWINPUTHEADER)
                user32.GetRawInputData(lparam, RID_INPUT, None, ctypes.byref(size), hdr_size)
                if size.value >= hdr_size:
                    buf = (ctypes.c_ubyte * size.value)()
                    if user32.GetRawInputData(
                        lparam, RID_INPUT, buf, ctypes.byref(size), hdr_size
                    ) >= hdr_size:
                        hdr = RAWINPUTHEADER.from_buffer(buf)
                        if hdr.dwType == RIM_TYPEKEYBOARD and hdr.hDevice:
                            self._last_raw_handle = int(hdr.hDevice)
                return 0
            if msg == WM_DEVICECHANGE:
                if wparam in (DBT_DEVICEARRIVAL, DBT_DEVICEREMOVECOMPLETE, DBT_DEVNODES_CHANGED):
                    self.gate.scan_devices()
                    if self.on_devices_changed:
                        self.on_devices_changed()
                    if wparam == DBT_DEVICEARRIVAL and self.on_drive_arrived:
                        self.on_drive_arrived()
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        self._wnd_proc_ref = WNDPROC(wnd_proc)
        cls = WNDCLASSEXW()
        cls.cbSize = ctypes.sizeof(WNDCLASSEXW)
        cls.lpfnWndProc = self._wnd_proc_ref
        cls.hInstance = hinst
        cls.lpszClassName = "KeyHuntRawInputMsgWin"
        user32.RegisterClassExW(ctypes.byref(cls))

        hwnd = user32.CreateWindowExW(
            0, cls.lpszClassName, "KeyHuntMsg", 0, 0, 0, 0, 0, HWND_MESSAGE, None, hinst, None
        )
        if hwnd:
            rid = RAWINPUTDEVICE(0x01, 0x06, RIDEV_INPUTSINK, hwnd)
            user32.RegisterRawInputDevices(ctypes.byref(rid), 1, ctypes.sizeof(RAWINPUTDEVICE))

        def ll_keyboard_proc(nCode, wParam, lParam):
            # Keep callback minimal: timestamp, check suppression/hotkey, enqueue, return.
            if nCode >= 0 and wParam in (WM_KEYDOWN, WM_SYSKEYDOWN):
                kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                ctrl = user32.GetKeyState(VK_CONTROL) & 0x8000
                alt = user32.GetKeyState(VK_MENU) & 0x8000
                shift = user32.GetKeyState(VK_SHIFT) & 0x8000
                if kb.vkCode == VK_K and ctrl and alt and shift:
                    self.response.emergency_unlock_all()
                    return user32.CallNextHookEx(self._hook_handle, nCode, wParam, lParam)

                injected = bool(kb.flags & LLKHF_INJECTED)
                source_id = self._resolve_source_id(injected)
                if not self.limited_mode and not self.response.paused:
                    if (
                        self.gate.is_device_suppressed(source_id)
                        or self.response.is_suppressed(source_id)
                        or self.response.should_drop_sneaky(source_id)
                    ):
                        return 1  # Suppress keystroke

                try:
                    self.event_queue.put_nowait(
                        HookKeyEvent(
                            timestamp=time.perf_counter(),
                            device_id=source_id,
                            injected=injected,
                        )
                    )
                except queue.Full:
                    pass
            return user32.CallNextHookEx(self._hook_handle, nCode, wParam, lParam)

        self._hook_proc_ref = HOOKPROC(ll_keyboard_proc)
        self._hook_handle = user32.SetWindowsHookExW(
            WH_KEYBOARD_LL, self._hook_proc_ref, None, 0
        )

        msg = wintypes.MSG()
        while not self._stop_event.is_set():
            res = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if res <= 0:
                break
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        if self._hook_handle:
            user32.UnhookWindowsHookEx(self._hook_handle)
            self._hook_handle = None
        if hwnd:
            user32.DestroyWindow(hwnd)

    def start(self) -> None:
        if self._worker_thread and self._worker_thread.is_alive():
            return
        self._stop_event.clear()
        self.gate.scan_devices()
        self._worker_thread = threading.Thread(
            target=self._worker_loop, name="KeyHuntWorker", daemon=True
        )
        self._worker_thread.start()
        if IS_WINDOWS:
            self._hook_thread = threading.Thread(
                target=self._hook_loop, name="KeyHuntHook", daemon=True
            )
            self._hook_thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        try:
            self.event_queue.put_nowait(None)
        except queue.Full:
            pass
        if IS_WINDOWS and self._hook_thread_id:
            from keyhunt.core.winapi import user32

            user32.PostThreadMessageW(self._hook_thread_id, WM_QUIT, 0, 0)
        if self._worker_thread:
            self._worker_thread.join(timeout=2.0)
        if self._hook_thread:
            self._hook_thread.join(timeout=2.0)
