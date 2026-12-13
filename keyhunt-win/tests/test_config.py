"""Tests for keyhunt.core.config."""

import json
from pathlib import Path

import pytest

from keyhunt.core.config import (
    ConfigError,
    DeviceEntry,
    KeyHuntSettings,
    hash_password,
    load_settings,
    save_settings,
    verify_password,
)


def test_load_defaults_when_missing(tmp_path: Path) -> None:
    cfg = load_settings(tmp_path / "settings.json")
    assert cfg.protection_mode == "normal"
    assert cfg.fast_mean_ms == 35.0


def test_save_and_load_valid_settings(tmp_path: Path) -> None:
    p = tmp_path / "settings.json"
    cfg = KeyHuntSettings(
        protection_mode="paranoid",
        trusted_devices=[DeviceEntry("046D", "C31C", "Logitech")],
        unlock_password_hash=hash_password("my-secret-pw"),
        settings_path=p,
    )
    # Normalize via save -> load
    cfg.trusted_devices = [DeviceEntry("046d", "c31c", "Logitech")]
    save_settings(cfg)
    loaded = load_settings(p)
    assert loaded.protection_mode == "paranoid"
    assert loaded.is_trusted("046d", "c31c")
    assert verify_password("my-secret-pw", loaded.unlock_password_hash)
    assert not verify_password("wrong", loaded.unlock_password_hash)


def test_reject_bad_mode_and_thresholds(tmp_path: Path) -> None:
    p = tmp_path / "bad.json"
    p.write_text(json.dumps({"protection_mode": "turbo"}), encoding="utf-8")
    with pytest.raises(ConfigError, match="protection_mode"):
        load_settings(p)

    p.write_text(json.dumps({"fast_mean_ms": -1}), encoding="utf-8")
    with pytest.raises(ConfigError, match="fast_mean_ms"):
        load_settings(p)

    p.write_text(json.dumps({"unlock_password_hash": "plaintext"}), encoding="utf-8")
    with pytest.raises(ConfigError, match="scrypt"):
        load_settings(p)

    p.write_text(
        json.dumps({"trusted_devices": [{"vendor_id": "ZZZZ", "product_id": "1234"}]}),
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="Malformed"):
        load_settings(p)
