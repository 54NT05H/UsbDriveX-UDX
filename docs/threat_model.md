# Threat Model

## Protected Assets
- Local Linux user session and shell/GUI applications.
- Privileged terminals (`xterm`, `gnome-terminal`, `konsole`, etc.) where injected commands could execute.

## Threat Actors & Vectors
1. **Unapproved USB HID Emulators** (e.g., programmable HID dongles or malicious cables) plugged into an unlocked or unattended Linux workstation.
2. **Compromised or Masquerading Approved Devices** that suddenly emit high-speed, machine-regular keystroke bursts.

## Mitigations in `keyhunt`
- **Pre-input / Early Device Gating (`gate.py`)**:
  - *Preferred*: USBGuard (`ImplicitPolicyTarget=block`) blocks unapproved USB HID devices in the kernel before they bind to `hid-generic` / `evdev`.
  - *Fallback*: `evdev.grab()` detaches unapproved keyboards from the desktop session upon discovery and logs `UNKNOWN_DEVICE`.
- **Behavioral Timing & Rate Detection (`detector.py`)**:
  - Detects abnormally low inter-key gaps (`SpeedDetector`), machine-uniform timing (`TimingDetector`), and high key-down bursts (`RateDetector`).
- **Context-Aware Window Inspection (`window.py`)**:
  - Flags input targeting blacklisted terminal classes on X11 while exempting allowlisted password managers (`autotype_allowlist`).
- **Graduated Response & Escalation (`response.py`)**:
  - Supports `paranoid` (salted `scrypt` password unlock), `normal` (timed grab), `sneaky` (drop N key-downs), and `logonly`, escalating repeat offenses within 60 seconds to `paranoid`.

## Out of Scope / Residual Risks
- **Userspace Race in evdev Fallback**: Without USBGuard, a fast HID device can inject several keystrokes between kernel device registration and userspace `dev.grab()`.
- **Randomized Jitter Evasion**: Timing heuristics can be evaded if an attacker adds human-like random delays and stays below `max_rate_per_sec`.
- **Wayland Window Blindness**: Wayland compositors do not expose focused window `WM_CLASS` to ordinary processes; window checks are automatically disabled under Wayland.
- **USB Mass Storage / File Scanning**: Explicitly out of scope.
