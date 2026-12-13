"""Configuration loader, validator, and salted scrypt password hashing."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

VALID_MODES = ("paranoid", "normal", "sneaky", "logonly")
_HEX_ID_RE = re.compile(r"^[0-9a-fA-F]{4}$")

_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32


class ConfigError(ValueError):
    """Raised when settings fail to load or validate."""


def resource_path(relative_path: str) -> Path:
    """Resolve bundled data file paths for both source runs and PyInstaller --onefile."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[3]))
    return base / relative_path


def get_app_data_dir() -> Path:
    """Return %APPDATA%\\KeyHunt (or fallback under home directory)."""
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "KeyHunt"
    return Path.home() / ".keyhunt"


def get_default_settings_path() -> Path:
    return get_app_data_dir() / "settings.json"


def get_default_log_path() -> Path:
    return get_app_data_dir() / "logs" / "events.jsonl"


@dataclass(frozen=True)
class DeviceEntry:
    """A trusted or blocked USB keyboard entry."""

    vendor_id: str
    product_id: str
    name: str = ""

    @property
    def usb_id(self) -> str:
        return f"{self.vendor_id}:{self.product_id}"


@dataclass
class KeyHuntSettings:
    """Validated runtime settings for KeyHunt for Windows."""

    protection_mode: str = "normal"
    block_seconds: float = 10.0
    fast_mean_ms: float = 35.0
    max_cv: float = 0.25
    max_rate_per_sec: int = 25
    window_size: int = 10
    sneaky_drop_count: int = 3
    escalation_count: int = 3
    escalation_window_seconds: float = 60.0
    window_blacklist: list[str] = field(
        default_factory=lambda: ["cmd.exe", "powershell.exe", "pwsh.exe", "wt.exe"]
    )
    autotype_allowlist: list[str] = field(
        default_factory=lambda: ["KeePass.exe", "KeePassXC.exe"]
    )
    trusted_devices: list[DeviceEntry] = field(default_factory=list)
    blocked_devices: list[DeviceEntry] = field(default_factory=list)
    scan_on_mount: bool = True
    scan_max_file_mb: int = 100
    scan_rules_path: str = field(
        default_factory=lambda: str(resource_path("rules/default_rules.json"))
    )
    hash_blocklist_path: str = field(
        default_factory=lambda: str(resource_path("rules/hash_blocklist.txt"))
    )
    log_path: str = field(default_factory=lambda: str(get_default_log_path()))
    unlock_password_hash: str = ""
    first_run_completed: bool = False
    settings_path: Path = field(default_factory=get_default_settings_path)

    def is_trusted(self, vendor_id: str, product_id: str) -> bool:
        vid, pid = vendor_id.lower(), product_id.lower()
        return any(d.vendor_id == vid and d.product_id == pid for d in self.trusted_devices)

    def is_blocked(self, vendor_id: str, product_id: str) -> bool:
        vid, pid = vendor_id.lower(), product_id.lower()
        return any(d.vendor_id == vid and d.product_id == pid for d in self.blocked_devices)


def hash_password(password: str, salt: bytes | None = None) -> str:
    """Hash an unlock password using salted hashlib.scrypt."""
    if not isinstance(password, str) or not password:
        raise ConfigError("Unlock password must be a non-empty string.")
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
            "unlock_password_hash must use 'scrypt$n$r$p$salt_hex$hash_hex' format."
        )
    try:
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        salt = bytes.fromhex(parts[4])
        expected = bytes.fromhex(parts[5])
    except ValueError as exc:
        raise ConfigError("Malformed scrypt parameters in unlock_password_hash.") from exc
    if n <= 1 or r <= 0 or p <= 0 or not salt or not expected:
        raise ConfigError("Invalid scrypt parameters in unlock_password_hash.")
    return n, r, p, salt, expected


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a candidate password against a salted scrypt hash."""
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


def normalize_usb_id(raw_id: Any, field_name: str = "id") -> str:
    if not isinstance(raw_id, str):
        raise ConfigError(f"{field_name} must be a 4-digit hex string.")
    cleaned = raw_id.strip().lower()
    if cleaned.startswith("0x"):
        cleaned = cleaned[2:]
    if not _HEX_ID_RE.match(cleaned):
        raise ConfigError(f"Malformed {field_name} '{raw_id}': expected 4 hex digits.")
    return cleaned


def _require_num(data: dict[str, Any], key: str, *, allow_zero: bool = False, as_int: bool = False) -> float | int:
    val = data.get(key)
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ConfigError(f"Field '{key}' must be a number.")
    if as_int and not isinstance(val, int):
        raise ConfigError(f"Field '{key}' must be an integer.")
    if allow_zero:
        if val < 0:
            raise ConfigError(f"Field '{key}' must be >= 0, got {val}.")
    else:
        if val <= 0:
            raise ConfigError(f"Field '{key}' must be > 0, got {val}.")
    return int(val) if as_int else float(val)


def _require_str_list(data: dict[str, Any], key: str) -> list[str]:
    val = data.get(key)
    if not isinstance(val, list) or not all(isinstance(x, str) and x.strip() for x in val):
        raise ConfigError(f"Field '{key}' must be a list of non-empty strings.")
    return [x.strip() for x in val]


def _parse_device_list(raw_list: Any, field_name: str) -> list[DeviceEntry]:
    if not isinstance(raw_list, list):
        raise ConfigError(f"Field '{field_name}' must be a list.")
    entries: list[DeviceEntry] = []
    for idx, item in enumerate(raw_list):
        if not isinstance(item, dict):
            raise ConfigError(f"{field_name}[{idx}] must be an object.")
        if "vendor_id" not in item or "product_id" not in item:
            raise ConfigError(f"{field_name}[{idx}] requires 'vendor_id' and 'product_id'.")
        vid = normalize_usb_id(item["vendor_id"], f"{field_name}[{idx}].vendor_id")
        pid = normalize_usb_id(item["product_id"], f"{field_name}[{idx}].product_id")
        name = item.get("name", "")
        if not isinstance(name, str):
            raise ConfigError(f"{field_name}[{idx}].name must be a string.")
        entries.append(DeviceEntry(vendor_id=vid, product_id=pid, name=name))
    return entries


def validate_settings_dict(
    raw: dict[str, Any], settings_path: Path | None = None
) -> KeyHuntSettings:
    """Validate a raw JSON dictionary and return KeyHuntSettings."""
    if not isinstance(raw, dict):
        raise ConfigError("Settings JSON root must be an object.")
    defaults = KeyHuntSettings()
    merged = {
        "protection_mode": raw.get("protection_mode", defaults.protection_mode),
        "block_seconds": raw.get("block_seconds", defaults.block_seconds),
        "fast_mean_ms": raw.get("fast_mean_ms", defaults.fast_mean_ms),
        "max_cv": raw.get("max_cv", defaults.max_cv),
        "max_rate_per_sec": raw.get("max_rate_per_sec", defaults.max_rate_per_sec),
        "window_size": raw.get("window_size", defaults.window_size),
        "sneaky_drop_count": raw.get("sneaky_drop_count", defaults.sneaky_drop_count),
        "escalation_count": raw.get("escalation_count", defaults.escalation_count),
        "escalation_window_seconds": raw.get(
            "escalation_window_seconds", defaults.escalation_window_seconds
        ),
        "window_blacklist": raw.get("window_blacklist", defaults.window_blacklist),
        "autotype_allowlist": raw.get("autotype_allowlist", defaults.autotype_allowlist),
        "trusted_devices": raw.get("trusted_devices", []),
        "blocked_devices": raw.get("blocked_devices", []),
        "scan_on_mount": raw.get("scan_on_mount", defaults.scan_on_mount),
        "scan_max_file_mb": raw.get("scan_max_file_mb", defaults.scan_max_file_mb),
        "scan_rules_path": raw.get("scan_rules_path", defaults.scan_rules_path),
        "hash_blocklist_path": raw.get("hash_blocklist_path", defaults.hash_blocklist_path),
        "log_path": raw.get("log_path", defaults.log_path),
        "unlock_password_hash": raw.get("unlock_password_hash", ""),
        "first_run_completed": raw.get("first_run_completed", False),
    }

    mode = merged["protection_mode"]
    if not isinstance(mode, str) or mode not in VALID_MODES:
        raise ConfigError(
            f"Unknown protection_mode '{mode}'. Must be one of: {', '.join(VALID_MODES)}."
        )

    block_seconds = float(_require_num(merged, "block_seconds"))
    fast_mean_ms = float(_require_num(merged, "fast_mean_ms"))
    max_cv = float(_require_num(merged, "max_cv", allow_zero=True))
    max_rate_per_sec = int(_require_num(merged, "max_rate_per_sec", as_int=True))
    window_size = int(_require_num(merged, "window_size", as_int=True))
    if window_size < 2:
        raise ConfigError("Field 'window_size' must be >= 2.")
    sneaky_drop_count = int(_require_num(merged, "sneaky_drop_count", as_int=True))
    escalation_count = int(_require_num(merged, "escalation_count", as_int=True))
    escalation_window_seconds = float(_require_num(merged, "escalation_window_seconds"))
    scan_max_file_mb = int(_require_num(merged, "scan_max_file_mb", as_int=True))

    if not isinstance(merged["scan_on_mount"], bool):
        raise ConfigError("Field 'scan_on_mount' must be a boolean.")
    if not isinstance(merged["first_run_completed"], bool):
        raise ConfigError("Field 'first_run_completed' must be a boolean.")

    for path_key in ("scan_rules_path", "hash_blocklist_path", "log_path"):
        val = merged[path_key]
        if not isinstance(val, str) or not val.strip():
            raise ConfigError(f"Field '{path_key}' must be a non-empty string.")

    pw_hash = merged["unlock_password_hash"]
    if not isinstance(pw_hash, str):
        raise ConfigError("Field 'unlock_password_hash' must be a string.")
    if pw_hash:
        _parse_scrypt_hash(pw_hash)

    return KeyHuntSettings(
        protection_mode=mode,
        block_seconds=block_seconds,
        fast_mean_ms=fast_mean_ms,
        max_cv=max_cv,
        max_rate_per_sec=max_rate_per_sec,
        window_size=window_size,
        sneaky_drop_count=sneaky_drop_count,
        escalation_count=escalation_count,
        escalation_window_seconds=escalation_window_seconds,
        window_blacklist=_require_str_list(merged, "window_blacklist"),
        autotype_allowlist=_require_str_list(merged, "autotype_allowlist"),
        trusted_devices=_parse_device_list(merged["trusted_devices"], "trusted_devices"),
        blocked_devices=_parse_device_list(merged["blocked_devices"], "blocked_devices"),
        scan_on_mount=merged["scan_on_mount"],
        scan_max_file_mb=scan_max_file_mb,
        scan_rules_path=merged["scan_rules_path"].strip(),
        hash_blocklist_path=merged["hash_blocklist_path"].strip(),
        log_path=merged["log_path"].strip(),
        unlock_password_hash=pw_hash,
        first_run_completed=merged["first_run_completed"],
        settings_path=settings_path or defaults.settings_path,
    )


def load_settings(path: str | Path | None = None) -> KeyHuntSettings:
    """Load settings from JSON; creates defaults if file does not exist yet."""
    target = Path(path) if path is not None else get_default_settings_path()
    if not target.exists():
        cfg = KeyHuntSettings(settings_path=target)
        return cfg
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"Failed to read settings at {target}: {exc}") from exc
    return validate_settings_dict(raw, settings_path=target)


def save_settings(cfg: KeyHuntSettings, path: str | Path | None = None) -> Path:
    """Persist KeyHuntSettings to JSON."""
    target = Path(path) if path is not None else cfg.settings_path
    payload = asdict(cfg)
    payload.pop("settings_path", None)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return target
