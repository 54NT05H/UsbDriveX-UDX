# KeyHunt for Windows Architecture

## Data Flow

```text
Device arrives (WM_DEVICECHANGE / Raw Input in core/monitor.py)
    │
    ▼
core/devices.py (enumerate_raw_keyboards)
    │  Filters RIM_TYPEKEYBOARD; ignores "KeyHunt-Demo*"
    ▼
core/gate.py (DeviceGate.scan_devices)
    ├── Unknown / Blocked ──► core/logger.py (UNKNOWN_DEVICE / DEVICE_BLOCKED)
    │                         ──► GUI alert (Devices page yellow highlight)
    │                         ──► WH_KEYBOARD_LL suppresses input until Trust/Block
    └── Trusted ──────────────► Passed to KeyboardMonitor

Low-level hook (core/monitor.py: WH_KEYBOARD_LL on dedicated thread)
    │  Callback ONLY: checks Ctrl+Alt+Shift+K, checks suppression,
    │  timestamps with time.perf_counter(), pushes HookKeyEvent to queue.Queue, returns.
    │  (No heavy work, no file I/O, no GUI calls in hook callback!)
    ▼
Worker thread reads queue.Queue (core/monitor.py:_worker_loop)
    │
    ▼
core/focus.py (FocusChecker.check, cached 250 ms)
    ├── EXEMPT ──► Skip SpeedDetector & TimingDetector
    ├── FLAG   ──► Finding("FOCUS")
    └── OK
    │
    ▼
core/detectors.py (DeviceDetectors.evaluate: Speed, Timing CV, Rate)
    │
    ▼  (any Finding)
core/response.py (ResponseEngine.handle_finding)
    ├── core/logger.py (FINDING logged BEFORE acting)
    ├── Apply protection_mode (paranoid / normal / sneaky / logonly)
    │   or escalate to paranoid on 3 findings within 60s
    ├── core/logger.py (RESPONSE_APPLIED / UNLOCKED)
    └── Qt Signal ──► gui/main_window.py (Dashboard, Events, ParanoidUnlockDialog)

USB drive mounts (GetDriveTypeW / WM_DEVICECHANGE)
    │
    ▼
core/scanner.py (DriveScanner in QThread)
    ├── Progress & FileScanResult via Qt Signals ──► gui/scan_page.py
    └── SCAN_STARTED / SCAN_MATCH / SCAN_FINISHED ──► core/logger.py
```

## Hook Callback Performance Guarantee
In `src/keyhunt/core/monitor.py`, `ll_keyboard_proc` performs only O(1) in-memory operations:
1. Checks `wParam in (WM_KEYDOWN, WM_SYSKEYDOWN)`.
2. Checks `Ctrl+Alt+Shift+K` via `GetKeyState`.
3. Checks in-memory suppression sets (`gate.is_device_suppressed`, `response.is_suppressed`).
4. Calls `time.perf_counter()` and `event_queue.put_nowait(...)`.

No disk I/O, regex, JSON parsing, Win32 process queries, or Qt widget calls ever occur on the hook thread.
