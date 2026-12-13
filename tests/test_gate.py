"""Tests for keyhunt.devices and keyhunt.gate."""

import json
from dataclasses import dataclass
from pathlib import Path

from keyhunt.config import AllowlistEntry, KeyhuntConfig, load_config, save_config
from keyhunt.devices import EV_KEY, KEY_A, KEY_ENTER, KEY_SPACE, discover_keyboards
from keyhunt.gate import DeviceGate, approve_device_in_config, revoke_device_in_config
from keyhunt.logger import EventLogger


@dataclass
class FakeInputInfo:
    vendor: int
    product: int


class FakeInputDevice:
    def __init__(
        self,
        *,
        vendor: int,
        product: int,
        name: str,
        phys: str,
        path: str,
        keys: list[int] | None = None,
    ) -> None:
        self.info = FakeInputInfo(vendor=vendor, product=product)
        self.name = name
        self.phys = phys
        self.path = path
        self._keys = keys if keys is not None else [KEY_A, KEY_ENTER, KEY_SPACE]
        self.grabbed = False

    def capabilities(self) -> dict[int, list[int]]:
        return {EV_KEY: self._keys}

    def grab(self) -> None:
        self.grabbed = True

    def ungrab(self) -> None:
        self.grabbed = False

    def close(self) -> None:
        pass


def test_discover_ignores_virtual_demo_and_non_keyboards() -> None:
    real_kb = FakeInputDevice(
        vendor=0x046D, product=0xC31C, name="Logitech USB", phys="usb-1", path="/dev/input/event1"
    )
    demo_kb = FakeInputDevice(
        vendor=0x1234,
        product=0x5678,
        name="keyhunt-demo-keyboard",
        phys="py-evdev-uinput",
        path="/dev/input/event2",
    )
    mouse = FakeInputDevice(
        vendor=0x046D,
        product=0xC077,
        name="USB Mouse",
        phys="usb-2",
        path="/dev/input/event3",
        keys=[272],  # BTN_LEFT only
    )
    found = discover_keyboards(device_factory=lambda: [real_kb, demo_kb, mouse])
    assert len(found) == 1
    assert found[0].identity.usb_id == "046d:c31c"


def test_gate_grabs_unknown_and_passes_approved(tmp_path: Path) -> None:
    log_path = tmp_path / "events.jsonl"
    cfg = KeyhuntConfig(
        allowlist=[AllowlistEntry(vendor_id="046d", product_id="c31c", name="Trusted")],
        log_path=str(log_path),
    )
    logger = EventLogger(log_path)

    trusted = FakeInputDevice(
        vendor=0x046D, product=0xC31C, name="Trusted", phys="usb-1", path="/dev/input/event1"
    )
    rogue = FakeInputDevice(
        vendor=0xCAFE, product=0xBABE, name="Rogue HID", phys="usb-2", path="/dev/input/event2"
    )
    gate = DeviceGate(
        cfg,
        logger,
        discover_fn=lambda: discover_keyboards(device_factory=lambda: [trusted, rogue]),
    )
    res = gate.scan()
    assert len(res.newly_approved) == 1
    assert res.newly_approved[0].identity.usb_id == "046d:c31c"
    assert trusted.grabbed is False

    assert len(res.newly_unknown) == 1
    assert res.newly_unknown[0].identity.usb_id == "cafe:babe"
    assert rogue.grabbed is True

    events = [json.loads(line)["event_type"] for line in log_path.read_text().splitlines()]
    assert "DEVICE_ATTACHED" in events
    assert "UNKNOWN_DEVICE" in events


def test_approve_and_revoke_updates_allowlist_and_reloads(tmp_path: Path) -> None:
    cfg_path = tmp_path / "keyhunt.toml"
    log_path = tmp_path / "events.jsonl"
    cfg = KeyhuntConfig(log_path=str(log_path), config_path=cfg_path)
    save_config(cfg)
    logger = EventLogger(log_path)

    rogue = FakeInputDevice(
        vendor=0xCAFE, product=0xBABE, name="New KB", phys="usb-2", path="/dev/input/event2"
    )
    gate = DeviceGate(
        cfg,
        logger,
        discover_fn=lambda: discover_keyboards(device_factory=lambda: [rogue]),
    )
    gate.scan()
    assert rogue.grabbed is True

    updated = approve_device_in_config("cafe", "babe", name="New KB", config_path=cfg_path)
    promoted = gate.reload_config(updated)
    assert len(promoted) == 1
    assert rogue.grabbed is False
    assert load_config(cfg_path).is_allowlisted("cafe", "babe")

    revoked_cfg, removed = revoke_device_in_config("cafe", "babe", config_path=cfg_path)
    assert removed is True
    assert not revoked_cfg.is_allowlisted("cafe", "babe")
