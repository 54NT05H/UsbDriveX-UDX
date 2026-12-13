"""Read-only signature & hash USB drive scanner (never executes or modifies files)."""

from __future__ import annotations

import hashlib
import json
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from keyhunt.core.logger import EventLogger

RISKY_EXTENSIONS = frozenset(
    {".exe", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".lnk", ".scr"}
)

DRIVE_REMOVABLE = 2


@dataclass(frozen=True)
class SignatureRule:
    name: str
    patterns: tuple[bytes, ...]
    condition: str = "any"  # any | all | at_least
    min_matches: int = 1
    description: str = ""

    def matches(self, data: bytes) -> bool:
        lowered = data.lower()
        hits = sum(1 for pat in self.patterns if pat.lower() in lowered)
        if self.condition == "any":
            return hits >= 1
        if self.condition == "all":
            return hits == len(self.patterns) and len(self.patterns) > 0
        if self.condition == "at_least":
            return hits >= self.min_matches
        return False


@dataclass(frozen=True)
class FileScanResult:
    path: str
    size: int
    sha256: str
    extension: str
    matched_rules: tuple[str, ...]
    risky_extension: bool
    verdict: str  # CLEAN | SUSPICIOUS | MATCHED | SKIPPED


@dataclass
class ScanSummary:
    root: str
    total_scanned: int = 0
    matched_count: int = 0
    suspicious_count: int = 0
    skipped_count: int = 0
    cancelled: bool = False
    results: list[FileScanResult] = field(default_factory=list)


def list_removable_drives() -> list[str]:
    """Return Windows removable drive roots (e.g. ['E:\\\\']) via GetDriveTypeW."""
    if os.name != "nt":
        return []
    try:
        from keyhunt.core.winapi import get_logical_drives_by_type

        return get_logical_drives_by_type(DRIVE_REMOVABLE)
    except Exception:
        return []


def load_signature_rules(path: str | Path) -> list[SignatureRule]:
    p = Path(path)
    if not p.exists():
        return []
    raw = json.loads(p.read_text(encoding="utf-8"))
    rules: list[SignatureRule] = []
    for item in raw.get("rules", []):
        patterns = tuple(str(pat).encode("utf-8") for pat in item.get("patterns", []))
        rules.append(
            SignatureRule(
                name=str(item["name"]),
                patterns=patterns,
                condition=str(item.get("condition", "any")),
                min_matches=int(item.get("min_matches", 1)),
                description=str(item.get("description", "")),
            )
        )
    return rules


def load_hash_blocklist(path: str | Path) -> set[str]:
    p = Path(path)
    if not p.exists():
        return set()
    hashes: set[str] = set()
    for line in p.read_text(encoding="utf-8").splitlines():
        cleaned = line.split("#", 1)[0].strip().lower()
        if len(cleaned) == 64:
            hashes.add(cleaned)
    return hashes


class DriveScanner:
    """Interruptible, read-only, signature-based file scanner."""

    def __init__(
        self,
        rules_path: str | Path,
        blocklist_path: str | Path,
        max_file_mb: int = 100,
        logger: EventLogger | None = None,
    ) -> None:
        self.rules = load_signature_rules(rules_path)
        self.blocklist = load_hash_blocklist(blocklist_path)
        self.max_bytes = max_file_mb * 1024 * 1024
        self.logger = logger

    def scan_directory(
        self,
        root: str | Path,
        cancel_event: threading.Event | None = None,
        on_progress: Callable[[int, str], None] | None = None,
        on_result: Callable[[FileScanResult], None] | None = None,
    ) -> ScanSummary:
        root_str = str(root)
        summary = ScanSummary(root=root_str)
        if self.logger:
            self.logger.log("SCAN_STARTED", identity=root_str, detail="USB/folder scan started")

        for dirpath, dirnames, filenames in os.walk(root_str, followlinks=False):
            if cancel_event and cancel_event.is_set():
                summary.cancelled = True
                break

            # Do not descend into symlinked directories
            dirnames[:] = [
                d for d in dirnames if not Path(dirpath, d).is_symlink()
            ]

            for fname in filenames:
                if cancel_event and cancel_event.is_set():
                    summary.cancelled = True
                    break

                fpath = Path(dirpath) / fname
                if fpath.is_symlink():
                    continue

                res = self._scan_single_file(fpath)
                summary.results.append(res)
                if res.verdict == "SKIPPED":
                    summary.skipped_count += 1
                else:
                    summary.total_scanned += 1
                    if res.verdict == "MATCHED":
                        summary.matched_count += 1
                        if self.logger:
                            self.logger.log(
                                "SCAN_MATCH",
                                identity=str(fpath),
                                detail=f"rules={','.join(res.matched_rules)} sha256={res.sha256[:12]}",
                            )
                    elif res.verdict == "SUSPICIOUS":
                        summary.suspicious_count += 1

                if on_result:
                    on_result(res)
                if on_progress:
                    on_progress(summary.total_scanned + summary.skipped_count, str(fpath))

        if self.logger:
            self.logger.log(
                "SCAN_FINISHED",
                identity=root_str,
                detail=(
                    f"scanned={summary.total_scanned}, matched={summary.matched_count}, "
                    f"suspicious={summary.suspicious_count}, skipped={summary.skipped_count}, "
                    f"cancelled={summary.cancelled}"
                ),
            )
        return summary

    def _scan_single_file(self, fpath: Path) -> FileScanResult:
        ext = fpath.suffix.lower()
        risky = ext in RISKY_EXTENSIONS
        try:
            size = fpath.stat().st_size
        except OSError:
            return FileScanResult(
                path=str(fpath),
                size=0,
                sha256="",
                extension=ext,
                matched_rules=(),
                risky_extension=risky,
                verdict="SKIPPED",
            )

        if size > self.max_bytes:
            return FileScanResult(
                path=str(fpath),
                size=size,
                sha256="",
                extension=ext,
                matched_rules=(),
                risky_extension=risky,
                verdict="SKIPPED",
            )

        try:
            data = fpath.read_bytes()
        except OSError:
            return FileScanResult(
                path=str(fpath),
                size=size,
                sha256="",
                extension=ext,
                matched_rules=(),
                risky_extension=risky,
                verdict="SKIPPED",
            )

        sha256 = hashlib.sha256(data).hexdigest()
        matched: list[str] = []
        if sha256 in self.blocklist:
            matched.append("SHA256-Blocklist")
        for rule in self.rules:
            if rule.matches(data):
                matched.append(rule.name)

        if matched:
            verdict = "MATCHED"
        elif risky:
            verdict = "SUSPICIOUS"
        else:
            verdict = "CLEAN"

        return FileScanResult(
            path=str(fpath),
            size=size,
            sha256=sha256,
            extension=ext,
            matched_rules=tuple(matched),
            risky_extension=risky,
            verdict=verdict,
        )
