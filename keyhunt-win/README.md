# KeyHunt for Windows

**KeyHunt for Windows** is a Windows 10/11 (64-bit) PySide6 desktop application that detects and suppresses automated keystroke injection (Rubber Ducky style HID emulators) and scans removable USB drives for suspicious files using read-only signature and SHA-256 checks.

## Honest Limits
- **Keystroke timing checks are heuristics.** An attacker who randomizes delays sufficiently can evade them.
- **User-mode reaction:** The app reacts to suspicious input via `WH_KEYBOARD_LL`, and a few keystrokes may get through before detection. Device allowlisting reduces this but does not remove it. For kernel/PnP-level control, see **Windows Device Installation Restrictions** (Group Policy) in [docs/threat_model.md](docs/threat_model.md).
- **File scanning is signature-based.** It catches known patterns only, not new or heavily obfuscated malware. It is not a replacement for antivirus.
- **Windows 10/11 64-bit only.** Wayland and Linux are out of scope for this build.

## Installation (From Source)
```powershell
cd keyhunt-win
python -m venv .venv
.\.venv\Scripts\pip install -e ".[dev]"
```

Launch the GUI:
```powershell
.\.venv\Scripts\python -m keyhunt.main
```

## First Run & Emergency Unlock
- On first launch, the **First-Run Wizard** explains what KeyHunt does, offers an admin-free limited mode or UAC elevation, sets your **Paranoid** unlock password (stored as a salted `hashlib.scrypt` hash in `%APPDATA%\KeyHunt\settings.json`), and displays the emergency unlock hotkey:
  **`Ctrl + Alt + Shift + K`** (always releases all locks and pauses protection).

## Using Each Page
- **Dashboard**: View the status banner (`PROTECTED`, `LOCKED`, `PAUSED`), current mode, findings today, last event, and toggle protection.
- **Devices**: View connected Raw Input keyboards (`RIM_TYPEKEYBOARD`). Unknown devices appear highlighted in yellow and are suppressed until you click **Trust** or **Block**.
- **Scan**: Select a removable drive (or browse a folder), click **Scan**, filter by `All` / `Suspicious` / `Matched`, **Cancel** anytime, or **Export CSV**.
- **Events**: Live filterable view of `%APPDATA%\KeyHunt\logs\events.jsonl` (without typed characters). **Clear View** clears the table without deleting the log file.
- **Settings**: Configure `protection_mode`, `block_seconds`, thresholds, `window_blacklist`, `autotype_allowlist`, scan options, and unlock password.
- **About**: Summary of scope, honest limits, and emergency unlock hotkey.

## Demo Tools (Harmless Text Only)
KeyHunt uses **Win32 `SendInput`** (Option b) for the local demo; Windows marks `SendInput` events with `LLKHF_INJECTED`, which `monitor.py` attributes to `KeyHunt-Demo-Injected`. Tradeoff: this requires no external microcontroller hardware, though it exercises the injected-event path rather than a physical USB HID descriptor.
> **Warning:** Both demo scripts emit synthetic keyboard input. Run them **only** on your own machine.

```powershell
python demo/human_sim.py --text "hello"
python demo/virtual_keyboard.py --text "hello" --interval-ms 5
```

## Building the Single-File Executable (`KeyHunt.exe`)
```powershell
.\.venv\Scripts\pyinstaller keyhunt.spec
```
Output: `dist\KeyHunt.exe` (single-file, windowed, with `rules/` and `assets/` bundled).

### SmartScreen & Antivirus Notice
Unsigned executables using low-level keyboard hooks (`WH_KEYBOARD_LL`) commonly trigger **Windows SmartScreen** warnings and occasional heuristic antivirus false positives. If you have a code-signing certificate, sign `dist\KeyHunt.exe` with `signtool.exe`. Otherwise, publish and verify the SHA-256 hash of `dist\KeyHunt.exe` (e.g. `Get-FileHash dist\KeyHunt.exe -Algorithm SHA256`).

## Running Tests
```powershell
.\.venv\Scripts\python -m pytest -v
```

See [docs/architecture.md](docs/architecture.md), [docs/threat_model.md](docs/threat_model.md), [docs/evaluation.md](docs/evaluation.md), and [docs/user_guide.md](docs/user_guide.md).
