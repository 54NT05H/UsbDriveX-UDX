# KeyHunt for Windows

KeyHunt is a Windows 10/11 desktop app for watching keyboard input and checking files on removable drives. It uses timing and rate heuristics to flag automated keystroke bursts, and read-only hashes and signatures to find known file patterns. It is not an antivirus replacement.

The keyboard hook runs in user mode. It can miss input before a finding is raised, and timing checks can be avoided. The file scanner only recognizes patterns in its local rules. Read [the threat model](docs/threat_model.md) before relying on it for a security decision.

## Requirements

- Windows 10 or 11, 64-bit
- Python 3.11 or newer for a source install

## Run from source

```powershell
cd keyhunt-win
python -m venv .venv
.\.venv\Scripts\pip install -e ".[dev]"
.\.venv\Scripts\python -m keyhunt.main
```

KeyHunt can run without elevation, but input blocking is disabled in limited mode. The app will offer to relaunch with administrator rights. It does not change Windows Group Policy.

On first launch, the wizard explains the available modes, sets the Paranoid-mode unlock password, and shows the emergency hotkey: **Ctrl + Alt + Shift + K**. That shortcut releases locks and pauses protection.

## Using the app

- **Dashboard** shows the current state, mode, recent findings, and protection toggle.
- **Devices** lists keyboards. Unknown devices are shown for review; choose **Trust** or **Block** deliberately.
- **Scan** checks a removable drive or selected folder. The scan is read-only; it does not run or remove files. You can cancel it or export the results as CSV.
- **Events** shows the event log in `%APPDATA%\KeyHunt\logs\events.jsonl`. It does not record typed characters. **Clear View** only clears the table on screen.
- **Settings** contains protection mode, thresholds, allowlists, scan options, and unlock-password controls.
- **About** summarizes the app's scope and limitations.

## Demo scripts

The scripts in `demo/` generate synthetic keyboard input for local testing. Use them only on a machine you own, and close other apps where accidental typing would be a problem.

```powershell
python demo/human_sim.py --text "hello"
python demo/virtual_keyboard.py --text "hello" --interval-ms 5
```

They exercise Windows' injected-input path; they do not create a physical USB HID device.

## Build a single-file executable

```powershell
.\.venv\Scripts\pyinstaller keyhunt.spec
```

The build is written to `dist\KeyHunt.exe`. Unsigned apps that use low-level keyboard hooks can trigger SmartScreen or antivirus warnings. If distributing a build, sign it when possible and publish a SHA-256 hash so recipients can verify the file.

## Architecture

![KeyHunt Module Architecture](docs/architecture.svg)

Interactive HTML version: [docs/keyhunt-architecture.html](docs/keyhunt-architecture.html).

### Start Reading Here
1. `src/keyhunt/main.py` — Small executable entry point.
2. `src/keyhunt/app.py` — Builds settings, services, and the main window.
3. `src/keyhunt/gui/main_window.py` — Connects pages to core callbacks and Qt signals.
4. `src/keyhunt/core/monitor.py` — Windows Raw Input + `WH_KEYBOARD_LL` hook + worker queue.

### Known Scope & Next Improvements
- `monitor.py` maps a hook event to the most recent Raw Input handle; multi-keyboard attribution still needs validation on real Windows hardware.
- Hook registration failures are not yet surfaced as a distinct inactive state in the UI.

## Tests

```powershell
.\.venv\Scripts\python -m pytest -v
```

The tests include pure-logic checks and an offscreen GUI smoke test. The hardware hook and device attribution still need validation on Windows with real keyboards.

More detail: [architecture](docs/architecture.md), [threat model](docs/threat_model.md), [detector evaluation](docs/evaluation.md), and [user guide](docs/user_guide.md).
