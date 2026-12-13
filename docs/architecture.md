# keyhunt Architecture

## Data Flow

```text
Device appears (udev or 2s rescan in gate.py / devices.py)
    │
    ▼
devices.py (discover_keyboards)
    │  Identifies EV_KEY keyboards (KEY_A, KEY_ENTER, KEY_SPACE)
    │  Ignores virtual "keyhunt-demo*" devices
    ▼
gate.py (DeviceGate.scan)
    ├── unknown  ──► logger.py (UNKNOWN_DEVICE) ──► dev.grab() (evdev fallback) or USBGuard block ──► wait for `keyhunt approve`
    └── approved ──► logger.py (DEVICE_ATTACHED) ──► monitor.py (KeyboardMonitor._start_reader)
                                                          │
                                                          ▼
                                             asyncio.Queue (KeyDownEvent)
                                                          │
                                                          ▼
                                             window.py (WindowDetector.check)
                                                ├── EXEMPT  ──► skip SpeedDetector & TimingDetector
                                                ├── FLAG    ──► Finding("WINDOW")
                                                ├── OK / UNKNOWN
                                                          │
                                                          ▼
                                             detector.py (DeviceDetectors.evaluate)
                                                ├── SpeedDetector
                                                ├── TimingDetector
                                                └── RateDetector
                                                          │
                                                          ▼  (any Finding)
                                             response.py (ResponseEngine.handle_finding)
                                                ├── logger.py (FINDING, before acting)
                                                ├── Apply policy (paranoid / normal / sneaky / logonly)
                                                │   with escalation to paranoid on repeat <= 60s
                                                └── logger.py (RESPONSE_APPLIED / UNLOCKED)
```

## Module Mapping

| Architecture Box | Module | Responsibility |
| --- | --- | --- |
| Config Loader | `src/keyhunt/config.py` | TOML loading, strict validation, salted `scrypt` password hashing |
| Device Discovery | `src/keyhunt/devices.py` | `/dev/input/event*` enumeration, keyboard capability check, virtual device filtering |
| Device Gate | `src/keyhunt/gate.py` | USBGuard policy helpers, `evdev.grab()` fallback, allowlist approval/revocation |
| Keyboard Monitor | `src/keyhunt/monitor.py` | Single `asyncio` event loop, per-device readers, `asyncio.Queue` event bus |
| Window Check | `src/keyhunt/window.py` | X11 `WM_CLASS` lookup (`python-xlib` or `xdotool`/`xprop`), Wayland graceful disable |
| Detectors | `src/keyhunt/detector.py` | Pure-logic `SpeedDetector`, `TimingDetector`, `RateDetector`, window reset |
| Response Engine | `src/keyhunt/response.py` | `paranoid`, `normal`, `sneaky`, `logonly` policies, non-blocking timers, escalation |
| Logger | `src/keyhunt/logger.py` | Append-only JSON Lines writer with `0600` permissions, zero keystroke content |
| CLI & Service | `src/keyhunt/cli.py`, `keyhunt.service` | `run`, `status`, `approve`, `revoke`, `check-config`, `selftest`, systemd unit |
