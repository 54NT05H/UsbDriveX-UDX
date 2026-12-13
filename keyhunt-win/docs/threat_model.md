# Threat Model (KeyHunt for Windows)

## Protected Assets
- Interactive Windows 10/11 desktop session.
- Privileged shells (`cmd.exe`, `powershell.exe`, `pwsh.exe`, `wt.exe`).
- User workstations exposed to untrusted USB ports or removable drives.

## Threats & Mitigations
1. **Unapproved USB HID Emulators**:
   - *Mitigation*: `core/devices.py` enumerates `RIM_TYPEKEYBOARD` devices via Raw Input; `core/gate.py` suppresses unknown devices through `WH_KEYBOARD_LL` until the user explicitly clicks **Trust**.
   - *Optional Stronger Control*: Administrators can enable **Windows Device Installation Restrictions** via Group Policy (`gpedit.msc` -> Computer Configuration -> Administrative Templates -> System -> Device Installation -> Device Installation Restrictions) to block unapproved USB device IDs at the kernel/PnP level. KeyHunt does not automate Group Policy edits.
2. **Automated Keystroke Bursts**:
   - *Mitigation*: `SpeedDetector`, `TimingDetector`, and `RateDetector` flag machine-speed or machine-uniform typing, escalating to `paranoid` lock on 3 findings in 60s.
3. **Suspicious Files on Removable USB Drives**:
   - *Mitigation*: `core/scanner.py` performs read-only SHA-256 blocklist and JSON signature checks on mount or on demand, flagging risky extensions separately.

## Honest Limits
- **User-mode hook race**: `WH_KEYBOARD_LL` runs in user mode; a few keystrokes may get through before detection or if KeyHunt is not elevated.
- **Timing heuristics**: Randomized human-like delays can evade timing detectors.
- **Signature-based scanning**: Catches known patterns only; not a replacement for full antivirus.
