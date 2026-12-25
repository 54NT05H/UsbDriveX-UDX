# Architecture

KeyHunt has two main paths: keyboard monitoring and file scanning. The GUI is built with PySide6; the timing detectors and response policy are kept separate from the Windows hook so they can be tested without a live keyboard.

## Keyboard monitoring

1. `core/monitor.py` registers a Raw Input message window and a `WH_KEYBOARD_LL` hook on a worker thread.
2. Raw Input messages update the most recently seen keyboard handle. The low-level hook uses that handle to look up a device in `DeviceGate`; injected events get a separate demo identity.
3. Unknown and blocked devices are held in the gate's suppression set. Other key-down events are queued for analysis.
4. The worker checks the foreground application in `core/focus.py`, then runs the speed, timing-variation, and rate detectors in `core/detectors.py`.
5. Findings go to `core/response.py`, which logs them and applies the configured response mode. The GUI receives state changes through callbacks/signals.

The hook callback does not write files or call Qt widgets. It does perform device lookups, lock-protected state checks, and queue operations, so the callback is not strictly constant-time.

**Device attribution is best-effort.** The low-level hook event does not include a Raw Input device handle. KeyHunt currently uses the last handle received by the Raw Input message window, which is not a reliable per-event pairing. Validate this on Windows with multiple physical keyboards before relying on per-device trust or suppression.

## Drive scanning

`core/scanner.py` walks the selected folder without following symbolic links, skips files it cannot read or that exceed the configured size, computes SHA-256, then checks the local blocklist and signature rules. It does not execute or modify scanned files. Results and progress are sent to the scan page from a background Qt thread.

## Important limitations

- The keyboard hook is a user-mode control, not a kernel or PnP block. Some input may arrive before the app reacts.
- Hook and Raw Input registration return values are not currently surfaced as an explicit “monitor ready” state. A failed registration could leave the UI appearing active when monitoring is not.
- Device-source attribution needs an event-correlation approach before per-device blocking can be treated as dependable.
- Signature matching only finds known byte patterns. The included rules are not a substitute for current antivirus protection.
