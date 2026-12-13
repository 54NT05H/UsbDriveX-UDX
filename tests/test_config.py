"""Tests for keyhunt.config."""

from pathlib import Path

import pytest

from keyhunt.config import (
    AllowlistEntry,
    ConfigError,
    KeyhuntConfig,
    hash_password,
    load_config,
    parse_vendor_product,
    save_config,
    verify_password,
)


def _write_toml(tmp_path: Path, body: str) -> Path:
    p = tmp_path / "keyhunt.toml"
    p.write_text(body, encoding="utf-8")
    return p


def test_load_valid_config(tmp_path: Path) -> None:
    pw_hash = hash_password("hunter2")
    cfg_file = _write_toml(
        tmp_path,
        f"""
policy = "paranoid"
block_seconds = 15.0
fast_mean_ms = 20.0
max_cv = 0.2
max_rate_per_sec = 30
window_blacklist = ["xterm", "cmd"]
autotype_allowlist = ["keepassxc"]
log_path = "/tmp/keyhunt.jsonl"
unlock_password_hash = "{pw_hash}"

[[allowlist]]
vendor_id = "046D"
product_id = "C31C"
name = "Logitech"
""",
    )
    cfg = load_config(cfg_file)
    assert cfg.policy == "paranoid"
    assert cfg.block_seconds == 15.0
    assert cfg.is_allowlisted("046d", "c31c")
    assert verify_password("hunter2", cfg.unlock_password_hash)
    assert not verify_password("wrong", cfg.unlock_password_hash)


def test_reject_unknown_policy(tmp_path: Path) -> None:
    cfg_file = _write_toml(tmp_path, 'policy = "aggressive"\n')
    with pytest.raises(ConfigError, match="Unknown policy"):
        load_config(cfg_file)


def test_reject_negative_thresholds(tmp_path: Path) -> None:
    cfg_file = _write_toml(tmp_path, "fast_mean_ms = -5.0\n")
    with pytest.raises(ConfigError, match="fast_mean_ms"):
        load_config(cfg_file)

    cfg_file2 = _write_toml(tmp_path, "block_seconds = 0\n")
    with pytest.raises(ConfigError, match="block_seconds"):
        load_config(cfg_file2)

    cfg_file3 = _write_toml(tmp_path, "max_cv = -0.1\n")
    with pytest.raises(ConfigError, match="max_cv"):
        load_config(cfg_file3)


def test_reject_malformed_ids(tmp_path: Path) -> None:
    cfg_file = _write_toml(
        tmp_path,
        """
[[allowlist]]
vendor_id = "ZZZZ"
product_id = "1234"
""",
    )
    with pytest.raises(ConfigError, match="Malformed"):
        load_config(cfg_file)

    with pytest.raises(ConfigError, match="Malformed"):
        parse_vendor_product("not-an-id")


def test_reject_plaintext_password_hash(tmp_path: Path) -> None:
    cfg_file = _write_toml(tmp_path, 'unlock_password_hash = "plaintext123"\n')
    with pytest.raises(ConfigError, match="scrypt"):
        load_config(cfg_file)


def test_missing_config_raises(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "missing.toml")


def test_save_and_reload_config(tmp_path: Path) -> None:
    cfg_file = tmp_path / "saved.toml"
    cfg = KeyhuntConfig(
        policy="sneaky",
        allowlist=[AllowlistEntry(vendor_id="1234", product_id="abcd", name="Test KB")],
        unlock_password_hash=hash_password("secret"),
        config_path=cfg_file,
    )
    save_config(cfg)
    reloaded = load_config(cfg_file)
    assert reloaded.policy == "sneaky"
    assert reloaded.is_allowlisted("1234", "abcd")
    assert verify_password("secret", reloaded.unlock_password_hash)
