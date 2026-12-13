"""Command-line interface for keyhunt."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from pathlib import Path
from typing import Sequence

from keyhunt.config import (
    DEFAULT_CONFIG_PATH,
    ConfigError,
    load_config,
    parse_vendor_product,
)
from keyhunt.detector import DeviceDetectors
from keyhunt.gate import (
    DeviceGate,
    approve_device_in_config,
    is_usbguard_available,
    revoke_device_in_config,
)
from keyhunt.logger import EventLogger
from keyhunt.monitor import KeyboardMonitor


def run_selftest() -> tuple[bool, list[str]]:
    """Run detectors against built-in synthetic timing data without touching real devices."""
    results: list[str] = []
    ok = True

    # 1. Human-like irregular typing should NOT trigger any finding
    det_human = DeviceDetectors(fast_mean_ms=25.0, max_cv=0.25, max_rate_per_sec=25, window_size=10)
    ts = 1000.0
    human_gaps = [120, 95, 180, 110, 145, 200, 88, 160, 130, 175, 105]
    human_findings = []
    human_findings.extend(det_human.evaluate(ts, "selftest-human"))
    for gap in human_gaps:
        ts += gap / 1000.0
        human_findings.extend(det_human.evaluate(ts, "selftest-human"))
    if human_findings:
        ok = False
        results.append(f"FAIL human-typing: expected 0 findings, got {len(human_findings)}")
    else:
        results.append("PASS human-typing: 0 findings")

    # 2. Uniform 5 ms burst MUST trigger SPEED and TIMING findings
    det_fast = DeviceDetectors(fast_mean_ms=25.0, max_cv=0.25, max_rate_per_sec=25, window_size=10)
    ts = 2000.0
    fast_findings = []
    fast_findings.extend(det_fast.evaluate(ts, "selftest-fast"))
    for _ in range(10):
        ts += 0.005
        fast_findings.extend(det_fast.evaluate(ts, "selftest-fast"))
    kinds = {f.kind for f in fast_findings}
    if "SPEED" in kinds and "TIMING" in kinds:
        results.append(f"PASS uniform-5ms: detected {sorted(kinds)}")
    else:
        ok = False
        results.append(f"FAIL uniform-5ms: expected SPEED and TIMING, got {sorted(kinds)}")

    # 3. High-rate burst (>25/s) MUST trigger RATE
    det_rate = DeviceDetectors(fast_mean_ms=25.0, max_cv=0.25, max_rate_per_sec=25, window_size=10)
    ts = 3000.0
    rate_findings = []
    for _ in range(27):
        ts += 0.030
        rate_findings.extend(det_rate.evaluate(ts, "selftest-rate"))
    if any(f.kind == "RATE" for f in rate_findings):
        results.append("PASS rate-burst: detected RATE")
    else:
        ok = False
        results.append("FAIL rate-burst: expected RATE finding")

    return ok, results


def _require_root() -> None:
    if os.name != "posix":
        raise PermissionError("keyhunt run requires Linux with root privileges for /dev/input access.")
    if os.geteuid() != 0:
        raise PermissionError(
            "keyhunt run must be executed as root (e.g., via sudo or systemd) to read /dev/input/event*."
        )


def _cmd_run(config_path: Path) -> int:
    try:
        _require_root()
        cfg = load_config(config_path)
    except (PermissionError, ConfigError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    logger = EventLogger(cfg.log_path, policy=cfg.policy)
    gate = DeviceGate(cfg, logger)
    monitor = KeyboardMonitor(cfg, logger, gate)
    try:
        asyncio.run(monitor.run())
    except KeyboardInterrupt:
        pass
    return 0


def _cmd_check_config(config_path: Path) -> int:
    try:
        cfg = load_config(config_path)
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1
    print(f"Configuration OK: {cfg.config_path} (policy={cfg.policy}, allowlist={len(cfg.allowlist)})")
    return 0


def _cmd_approve(config_path: Path, device_spec: str, name: str) -> int:
    try:
        vid, pid = parse_vendor_product(device_spec)
        cfg = approve_device_in_config(vid, pid, name=name, config_path=config_path)
    except ConfigError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Approved {vid}:{pid} in {cfg.config_path} (total allowlisted: {len(cfg.allowlist)}).")
    return 0


def _cmd_revoke(config_path: Path, device_spec: str) -> int:
    try:
        vid, pid = parse_vendor_product(device_spec)
        cfg, removed = revoke_device_in_config(vid, pid, config_path=config_path)
    except ConfigError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    if not removed:
        print(f"Device {vid}:{pid} was not in {cfg.config_path}.")
        return 1
    print(f"Revoked {vid}:{pid} from {cfg.config_path}.")
    return 0


def _cmd_status(config_path: Path) -> int:
    try:
        cfg = load_config(config_path)
    except ConfigError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(f"Config:   {cfg.config_path}")
    print(f"Policy:   {cfg.policy}")
    print(f"USBGuard: {'available' if is_usbguard_available() else 'not installed (evdev fallback)'}")
    print(f"Log path: {cfg.log_path}")
    print(f"Allowlist ({len(cfg.allowlist)}):")
    for entry in cfg.allowlist:
        label = f" ({entry.name})" if entry.name else ""
        print(f"  - {entry.usb_id}{label}")

    log_file = Path(cfg.log_path)
    if log_file.exists():
        lines = log_file.read_text(encoding="utf-8").splitlines()[-5:]
        print(f"Recent events ({len(lines)}):")
        for line in lines:
            try:
                ev = json.loads(line)
                print(f"  [{ev.get('timestamp')}] {ev.get('event_type')}: {ev.get('detail')}")
            except json.JSONDecodeError:
                continue
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="keyhunt", description="Linux USB keystroke-injection defense")
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG_PATH,
        help=f"Path to TOML configuration file (default: {DEFAULT_CONFIG_PATH})",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("run", help="Start the keyhunt monitor daemon (requires root)")
    sub.add_parser("status", help="Show current configuration, allowlist, and recent events")
    sub.add_parser("check-config", help="Validate the configuration file and exit")
    sub.add_parser("selftest", help="Run built-in synthetic detector self-tests")

    p_app = sub.add_parser("approve", help="Approve a keyboard <vendor:product> in the allowlist")
    p_app.add_argument("device", help="Device ID in <vendor>:<product> hex format (e.g. 046d:c31c)")
    p_app.add_argument("--name", default="", help="Optional human-readable device name")

    p_rev = sub.add_parser("revoke", help="Remove a keyboard <vendor:product> from the allowlist")
    p_rev.add_argument("device", help="Device ID in <vendor>:<product> hex format (e.g. 046d:c31c)")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "selftest":
        ok, lines = run_selftest()
        for line in lines:
            print(line)
        return 0 if ok else 1
    if args.command == "check-config":
        return _cmd_check_config(args.config)
    if args.command == "approve":
        return _cmd_approve(args.config, args.device, args.name)
    if args.command == "revoke":
        return _cmd_revoke(args.config, args.device)
    if args.command == "status":
        return _cmd_status(args.config)
    if args.command == "run":
        return _cmd_run(args.config)
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
