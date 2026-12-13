"""Configuration loader, validator, and password hashing for keyhunt."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

import tomli_w

DEFAULT_CONFIG_PATH = Path("/etc/keyhunt/keyhunt.toml")
VALID_POLICIES = ("paranoid", "normal", "sneaky", "logonly")
_HEX_ID_RE = re.compile(r"^[0-9a-fA-F]{4}$")

_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32


class ConfigError(ValueError):
    """Raised when configuration loading or validation fails."""


@dataclass(frozen=True)
class AllowlistEntry:
    """An approved USB keyboard identity."""

    vendor_id: str
    product_id: str
    name: str = ""

    @property
    def usb_id(self) -> str:
        return f"{self.vendor_id}:{self.product_id}"


@dataclass
class KeyhuntConfig:
    """Validated runtime configuration for keyhunt."""

    policy: str = "normal"
    block_seconds: float = 10.0
    sneaky_drop_count: int = 3
    escalation_window_seconds: float = 60.0
    rescan_interval_seconds: float = 2.0
    fast_mean_ms: float = 25.0
    max_cv: float = 0.25
    max_rate_per_sec: int = 25
    window_size: int = 10
    window_blacklist: list[str] = field(default_factory=list)
    autotype_allowlist: list[str] = field(default_factory=list)
    allowlist: list[AllowlistEntry] = field(default_factory=list)
    log_path: str = "/var/log/keyhunt/events.jsonl"
    unlock_password_hash: str = ""
    config_path: Path = DEFAULT_CONFIG_PATH

    def is_allowlisted(self, vendor_id: str, product_id: str) -> bool:
        vid = vendor_id.lower()
        pid = product_id.lower()
        return any(
            entry.vendor_id == vid and entry.product_id == pid
            for entry in self.allowlist
        )


def hash_password(password: str, salt: bytes | None = None) -> str:
    """Hash an unlock password using salted scrypt."""
    if not isinstance(password, str) or not password:
        raise ConfigError("Password must be a non-empty string.")
    if salt is None:
        salt = os.urandom(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${digest.hex()}"


def _parse_scrypt_hash(stored_hash: str) -> tuple[int, int, int, bytes, bytes]:
    parts = stored_hash.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        raise ConfigError(
            "unlock_password_hash must be in 'scrypt$n$r$p$salt_hex$hash_hex' format."
        )
    try:
        n = int(parts[1])
        r = int(parts[2])
        p = int(parts[3])
        salt = bytes.fromhex(parts[4])
        expected = bytes.fromhex(parts[5])
    except ValueError as exc:
        raise ConfigError("Malformed scrypt parameters in unlock_password_hash.") from exc
    if n <= 1 or r <= 0 or p <= 0 or not salt or not expected:
        raise ConfigError("Invalid scrypt parameters in unlock_password_hash.")
    return n, r, p, salt, expected


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored salted scrypt hash."""
    if not password or not stored_hash:
        return False
    try:
        n, r, p, salt, expected = _parse_scrypt_hash(stored_hash)
    except ConfigError:
        return False
    candidate = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=len(expected),
    )
    return hmac.compare_digest(candidate, expected)


def normalize_usb_id(raw_id: str, field_name: str = "id") -> str:
    """Validate and normalize a 4-digit hex USB vendor or product ID."""
    if not isinstance(raw_id, str):
        raise ConfigError(f"{field_name} must be a 4-digit hex string, got {type(raw_id).__name__}.")
    cleaned = raw_id.strip().lower()
    if cleaned.startswith("0x"):
        cleaned = cleaned[2:]
    if not _HEX_ID_RE.match(cleaned):
        raise ConfigError(f"Malformed {field_name} '{raw_id}': expected 4 hex digits (e.g. '046d').")
    return cleaned


def parse_vendor_product(spec: str) -> tuple[str, str]:
    """Parse a '<vendor>:<product>' CLI string into normalized hex IDs."""
    if not isinstance(spec, str) or ":" not in spec:
        raise ConfigError(f"Malformed device ID '{spec}': expected '<vendor>:<product>' (e.g. '046d:c31c').")
    parts = spec.split(":", 1)
    return normalize_usb_id(parts[0], "vendor_id"), normalize_usb_id(parts[1], "product_id")


def _require_number(data: dict[str, Any], key: str, *, allow_zero: bool = False, as_int: bool = False) -> float | int:
    val = data.get(key)
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ConfigError(f"Field '{key}' must be a number, got {type(val).__name__}.")
    if as_int and not isinstance(val, int):
        raise ConfigError(f"Field '{key}' must be an integer.")
    if allow_zero:
        if val < 0:
            raise ConfigError(f"Field '{key}' must be >= 0, got {val}.")
    else:
        if val <= 0:
            raise ConfigError(f"Field '{key}' must be > 0, got {val}.")
    return int(val) if as_int else float(val)


def _require_string_list(data: dict[str, Any], key: str) -> list[str]:
    val = data.get(key, [])
    if not isinstance(val, list) or not all(isinstance(item, str) and item.strip() for item in val):
        raise ConfigError(f"Field '{key}' must be a list of non-empty strings.")
    return [item.strip() for item in val]


def validate_config_dict(raw: dict[str, Any], config_path: Path = DEFAULT_CONFIG_PATH) -> KeyhuntConfig:
    """Validate a raw TOML dictionary and return a KeyhuntConfig."""
    policy = raw.get("policy", "normal")
    if not isinstance(policy, str) or policy not in VALID_POLICIES:
        raise ConfigError(
            f"Unknown policy '{policy}'. Must be one of: {', '.join(VALID_POLICIES)}."
        )

    defaults = KeyhuntConfig()
    merged = {
        "block_seconds": raw.get("block_seconds", defaults.block_seconds),
        "sneaky_drop_count": raw.get("sneaky_drop_count", defaults.sneaky_drop_count),
        "escalation_window_seconds": raw.get(
            "escalation_window_seconds", defaults.escalation_window_seconds
        ),
        "rescan_interval_seconds": raw.get(
            "rescan_interval_seconds", defaults.rescan_interval_seconds
        ),
        "fast_mean_ms": raw.get("fast_mean_ms", defaults.fast_mean_ms),
        "max_cv": raw.get("max_cv", defaults.max_cv),
        "max_rate_per_sec": raw.get("max_rate_per_sec", defaults.max_rate_per_sec),
        "window_size": raw.get("window_size", defaults.window_size),
    }

    block_seconds = float(_require_number(merged, "block_seconds"))
    sneaky_drop_count = int(_require_number(merged, "sneaky_drop_count", as_int=True))
    escalation_window_seconds = float(_require_number(merged, "escalation_window_seconds"))
    rescan_interval_seconds = float(_require_number(merged, "rescan_interval_seconds"))
    fast_mean_ms = float(_require_number(merged, "fast_mean_ms"))
    max_cv = float(_require_number(merged, "max_cv", allow_zero=True))
    max_rate_per_sec = int(_require_number(merged, "max_rate_per_sec", as_int=True))
    window_size = int(_require_number(merged, "window_size", as_int=True))
    if window_size < 2:
        raise ConfigError(f"Field 'window_size' must be >= 2, got {window_size}.")

    window_blacklist = _require_string_list(raw, "window_blacklist")
    autotype_allowlist = _require_string_list(raw, "autotype_allowlist")

    raw_allowlist = raw.get("allowlist", [])
    if not isinstance(raw_allowlist, list):
        raise ConfigError("Field 'allowlist' must be a list of tables.")
    allowlist: list[AllowlistEntry] = []
    for idx, entry in enumerate(raw_allowlist):
        if not isinstance(entry, dict):
            raise ConfigError(f"allowlist[{idx}] must be a table.")
        if "vendor_id" not in entry or "product_id" not in entry:
            raise ConfigError(f"allowlist[{idx}] must include 'vendor_id' and 'product_id'.")
        vid = normalize_usb_id(entry["vendor_id"], f"allowlist[{idx}].vendor_id")
        pid = normalize_usb_id(entry["product_id"], f"allowlist[{idx}].product_id")
        name = entry.get("name", "")
        if not isinstance(name, str):
            raise ConfigError(f"allowlist[{idx}].name must be a string.")
        allowlist.append(AllowlistEntry(vendor_id=vid, product_id=pid, name=name))

    log_path = raw.get("log_path", defaults.log_path)
    if not isinstance(log_path, str) or not log_path.strip():
        raise ConfigError("Field 'log_path' must be a non-empty string.")

    unlock_password_hash = raw.get("unlock_password_hash", "")
    if not isinstance(unlock_password_hash, str):
        raise ConfigError("Field 'unlock_password_hash' must be a string.")
    if unlock_password_hash:
        _parse_scrypt_hash(unlock_password_hash)

    return KeyhuntConfig(
        policy=policy,
        block_seconds=block_seconds,
        sneaky_drop_count=sneaky_drop_count,
        escalation_window_seconds=escalation_window_seconds,
        rescan_interval_seconds=rescan_interval_seconds,
        fast_mean_ms=fast_mean_ms,
        max_cv=max_cv,
        max_rate_per_sec=max_rate_per_sec,
        window_size=window_size,
        window_blacklist=window_blacklist,
        autotype_allowlist=autotype_allowlist,
        allowlist=allowlist,
        log_path=log_path.strip(),
        unlock_password_hash=unlock_password_hash,
        config_path=config_path,
    )


def load_config(path: str | Path | None = None) -> KeyhuntConfig:
    """Load and validate a TOML configuration file."""
    cfg_path = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    if not cfg_path.exists():
        raise ConfigError(f"Configuration file not found: {cfg_path}")
    try:
        with cfg_path.open("rb") as fh:
            raw = tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"Invalid TOML in {cfg_path}: {exc}") from exc
    return validate_config_dict(raw, config_path=cfg_path)


def save_config(cfg: KeyhuntConfig, path: str | Path | None = None) -> Path:
    """Persist a KeyhuntConfig back to TOML."""
    target = Path(path) if path is not None else cfg.config_path
    data: dict[str, Any] = {
        "policy": cfg.policy,
        "block_seconds": cfg.block_seconds,
        "sneaky_drop_count": cfg.sneaky_drop_count,
        "escalation_window_seconds": cfg.escalation_window_seconds,
        "rescan_interval_seconds": cfg.rescan_interval_seconds,
        "fast_mean_ms": cfg.fast_mean_ms,
        "max_cv": cfg.max_cv,
        "max_rate_per_sec": cfg.max_rate_per_sec,
        "window_size": cfg.window_size,
        "window_blacklist": cfg.window_blacklist,
        "autotype_allowlist": cfg.autotype_allowlist,
        "log_path": cfg.log_path,
        "unlock_password_hash": cfg.unlock_password_hash,
        "allowlist": [
            {"vendor_id": e.vendor_id, "product_id": e.product_id, "name": e.name}
            for e in cfg.allowlist
        ],
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("wb") as fh:
        tomli_w.dump(data, fh)
    return target
