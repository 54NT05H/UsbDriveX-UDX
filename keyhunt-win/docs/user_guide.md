# User guide

## First launch

Start `KeyHunt.exe`, or run `python -m keyhunt.main` from the source environment. The first-run wizard explains the protection modes and asks you to set a password for Paranoid-mode unlocks.

KeyHunt can run without administrator rights, but input blocking is disabled in that mode. If you want blocking, choose the administrator relaunch and approve the Windows UAC prompt. The emergency shortcut is **Ctrl + Alt + Shift + K**; it releases current locks and pauses protection.

## Pages

- **Dashboard:** protection state, active mode, today's findings, most recent event, and the protection toggle.
- **Devices:** connected keyboards and their trust state. Check the device identity before choosing **Trust** or **Block**.
- **Scan:** choose a removable drive or folder, start a read-only scan, and filter results by All, Suspicious, or Matched. You can cancel a scan or export its results to CSV.
- **Events:** filter the event log at `%APPDATA%\KeyHunt\logs\events.jsonl`. Typed characters are not logged. **Clear View** clears the visible table, not the log file.
- **Settings:** protection mode, response duration, detector thresholds, application lists, scan options, and unlock password.
- **About:** scope, limitations, and emergency shortcut.

## If something goes wrong

If protection appears enabled but keyboard blocking does not work, check whether KeyHunt is running with administrator rights. The current build also does not report hook-registration failure as a distinct status, so a visible “protected” state is not proof that the Windows hook is active.

An unsigned build may produce a SmartScreen or antivirus warning because of its low-level keyboard hook. Only run a build you trust. When sharing one, verify its publisher or SHA-256 hash.
