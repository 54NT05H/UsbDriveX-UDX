# KeyHunt for Windows User Guide

## First Run
1. Launch `KeyHunt.exe` (or `python -m keyhunt.main`).
2. The **First-Run Wizard** explains what KeyHunt does, lets you relaunch as Administrator (or continue in admin-free limited mode), sets your Paranoid unlock password, and shows the emergency hotkey **`Ctrl+Alt+Shift+K`**.

## Pages
- **Dashboard**: View protection status (`PROTECTED`, `LOCKED`, `PAUSED`), current mode, today's findings count, last event, and toggle protection.
- **Devices**: View connected keyboards. Unknown devices are highlighted in yellow and suppressed until you click **Trust** or **Block**.
- **Scan**: Select a removable USB drive (or browse any folder), click **Scan**, filter by `All` / `Suspicious` / `Matched`, **Cancel** at any time, or **Export CSV**.
- **Events**: Live filterable view of `%APPDATA%\KeyHunt\logs\events.jsonl`. **Clear View** clears the table only without deleting the log file.
- **Settings**: Configure protection mode, `block_seconds`, detector thresholds, `window_blacklist`, `autotype_allowlist`, scan options, and unlock password.
- **About**: Review protection scope, honest limits, and the emergency unlock hotkey.

## Emergency Unlock
Press **`Ctrl+Alt+Shift+K`** at any time to immediately release all keyboard locks and pause protection.
