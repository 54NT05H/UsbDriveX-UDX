"""Tests for keyhunt.core.devices and keyhunt.core.gate."""

import json
from pathlib import Path

from keyhunt.core.config import DeviceEntry, KeyHuntSettings, load_settings, save_settings
from keyhunt.core.devices import KeyboardDevice
from keyhunt.core.gate import DeviceGate
from keyhunt.core.logger import EventLogger


def test_gate_unknown_trusted_demo_and_persistence(tmp_path: Path) -> None:
    cfg_path = tmp_path / "settings.json"
    log_path = tmp_path / "events.jsonl"
    cfg = KeyHuntSettings(
        trusted_devices=[DeviceEntry("046d", "c31c", "Trusted KB")],
        log_path=str(log_path),
        settings_path=cfg_path,
    )
    save_settings(cfg)
    logger = EventLogger(log_path)

    trusted = KeyboardDevice(handle=1, vendor_id="046d", product_id="c31c", name="Trusted KB")
    rogue = KeyboardDevice(handle=2, vendor_id="cafe", product_id="babe", name="Rogue HID")
    demo = KeyboardDevice(
        handle=3,
        vendor_id="1234",
        product_id="5678",
        name="KeyHunt-Demo-Keyboard",
        is_demo=True,
    )

    gate = DeviceGate(cfg, logger, enumerator=lambda: [trusted, rogue, demo])
    newly_unknown = gate.scan_devices()

    assert [d.usb_id for d in newly_unknown] == ["cafe:babe"]
    assert not gate.is_device_suppressed(trusted.device_id)
    assert gate.is_device_suppressed(rogue.device_id)
    views = {v.device.usb_id: v.status for v in gate.list_views()}
    assert views == {"046d:c31c": "Trusted", "cafe:babe": "Unknown"}

    # Trust rogue device and verify persistence across reload
    gate.trust_device("cafe", "babe", "Rogue HID")
    assert not gate.is_device_suppressed(rogue.device_id)
    reloaded = load_settings(cfg_path)
    assert reloaded.is_trusted("cafe", "babe")

    # Block rogue device and verify persistence across reload
    gate.block_device("cafe", "babe", "Rogue HID")
    assert gate.is_device_suppressed(rogue.device_id)
    reloaded2 = load_settings(cfg_path)
    assert reloaded2.is_blocked("cafe", "babe")

    events = [json.loads(line)["event_type"] for line in log_path.read_text().splitlines()]
    assert "UNKNOWN_DEVICE" in events
    assert "DEVICE_TRUSTED" in events
    assert "DEVICE_BLOCKED" in events
