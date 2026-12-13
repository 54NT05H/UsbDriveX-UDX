# keyhunt

`keyhunt` is a defensive Linux daemon and CLI that protects workstations against automated USB keystroke-injection devices.

## What It Protects Against
- **Unapproved HID keyboards**: Gates newly attached keyboards against an explicit `vendor:product` allowlist (via USBGuard when available, or an `evdev.grab()` fallback).
- **Automated keystroke bursts**: Monitors approved keyboards for abnormally fast mean inter-key gaps (`SpeedDetector`), machine-uniform timing (`TimingDetector`), and high key-down rates (`RateDetector`).
- **High-risk target windows (X11)**: Flags input directed at blacklisted terminal classes (`window_blacklist`) while exempting configured password-manager autotype windows (`autotype_allowlist`).
- **Tamper-resistant audit logging**: Logs device lifecycle, findings, and responses to an append-only `0600` JSON Lines file without ever recording typed characters.

## What It Does Not Protect Against
- **USB Mass Storage malware / file scanning**: Out of scope.
- **Human-paced randomized injection**: Attackers who add human-like jitter and stay below `max_rate_per_sec` can evade timing heuristics.

## Honest Limits
- **Userspace monitoring reacts after input starts.** The device gate is the only component that prevents early keystrokes, and it works fully only through **USBGuard** (`ImplicitPolicyTarget=block`). The `evdev` fallback detects and calls `dev.grab()` after the kernel registers the device, so a few early keystrokes may get through.
- **Timing checks are heuristics.** An attacker who randomizes delays sufficiently can evade `SpeedDetector`, `TimingDetector`, and `RateDetector`.
- **Wayland limitation.** Wayland does not expose focused-window `WM_CLASS` to ordinary processes. When no X11 session is available, `keyhunt` disables the window check, logs that it is disabled, and continues.
- **File scanning of USB drives is out of scope** and is not implemented.

## Installation (Ubuntu 22.04+ / Python 3.10+)

```bash
python3 -m venv /opt/keyhunt-venv
/opt/keyhunt-venv/bin/pip install -e ".[x11]"
sudo mkdir -p /etc/keyhunt /var/log/keyhunt
sudo cp keyhunt.example.toml /etc/keyhunt/keyhunt.toml
```

Generate a salted `scrypt` unlock password hash for `paranoid` mode:

```bash
/opt/keyhunt-venv/bin/python -c "from keyhunt.config import hash_password; print(hash_password('your-strong-password'))"
```

Paste the output into `unlock_password_hash` in `/etc/keyhunt/keyhunt.toml`.

### Optional Systemd Service

```bash
sudo ln -sf /opt/keyhunt-venv/bin/keyhunt /usr/local/bin/keyhunt
sudo cp keyhunt.service /etc/systemd/system/keyhunt.service
sudo systemctl daemon-reload
sudo systemctl enable --now keyhunt.service
```

## Generating the USBGuard Policy (Recommended Gate)

```bash
sudo apt install usbguard
sudo usbguard generate-policy > /etc/usbguard/rules.conf
# Ensure ImplicitPolicyTarget=block in /etc/usbguard/usbguard-daemon.conf
sudo systemctl restart usbguard
```

## Approving or Revoking a Keyboard

```bash
sudo keyhunt --config /etc/keyhunt/keyhunt.toml approve 046d:c31c --name "Logitech USB"
sudo keyhunt --config /etc/keyhunt/keyhunt.toml revoke 046d:c31c
sudo keyhunt --config /etc/keyhunt/keyhunt.toml check-config
sudo keyhunt --config /etc/keyhunt/keyhunt.toml status
```

## Running the Harmless Demo (No Attack Hardware Needed)

> **Warning:** Both demo scripts emit synthetic keyboard input via Linux `uinput`. Run them **only** on your own machine.

```bash
# Dry-run timestamps (no root required)
python3 demo/human_sim.py --dry-run
python3 demo/virtual_keyboard.py --dry-run --interval-ms 5

# Live uinput synthetic typing (Linux root required)
sudo python3 demo/human_sim.py --text "hello world test"
sudo python3 demo/virtual_keyboard.py --text "hello world test" --interval-ms 5
```

## Running Self-Tests and Full Test Suite

```bash
keyhunt selftest
pytest -v
```

See [docs/architecture.md](docs/architecture.md), [docs/threat_model.md](docs/threat_model.md), and [docs/evaluation.md](docs/evaluation.md) for details.
