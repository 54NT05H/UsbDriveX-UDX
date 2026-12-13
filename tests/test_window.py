"""Tests for keyhunt.window."""

import logging

from keyhunt.window import WindowDetector, WindowStatus, parse_xprop_wm_class


def test_parse_xprop_wm_class() -> None:
    out = 'WM_CLASS(STRING) = "xterm", "XTerm"\n'
    assert parse_xprop_wm_class(out) == ("xterm", "XTerm")
    assert parse_xprop_wm_class("WM_CLASS:  not found.") == ()


def test_blacklisted_window_flags() -> None:
    det = WindowDetector(
        window_blacklist=["xterm", "powershell"],
        autotype_allowlist=["keepassxc"],
        wm_class_provider=lambda: ("xterm", "XTerm"),
        x11_available=True,
    )
    res = det.check(100.0, "kb0")
    assert res.status == WindowStatus.FLAG
    assert res.finding is not None
    assert res.finding.kind == "WINDOW"
    assert "xterm" in res.finding.detail


def test_allowlisted_window_returns_exempt() -> None:
    det = WindowDetector(
        window_blacklist=["xterm"],
        autotype_allowlist=["keepassxc"],
        wm_class_provider=lambda: ("keepassxc", "KeePassXC"),
        x11_available=True,
    )
    res = det.check(100.0, "kb0")
    assert res.status == WindowStatus.EXEMPT
    assert res.finding is None


def test_normal_window_returns_ok() -> None:
    det = WindowDetector(
        window_blacklist=["xterm"],
        autotype_allowlist=["keepassxc"],
        wm_class_provider=lambda: ("firefox", "Navigator"),
        x11_available=True,
    )
    res = det.check(100.0, "kb0")
    assert res.status == WindowStatus.OK
    assert res.finding is None


def test_wayland_or_no_x11_returns_unknown_and_logs(caplog) -> None:
    with caplog.at_level(logging.INFO):
        det = WindowDetector(
            window_blacklist=["xterm"],
            x11_available=False,
        )
    assert not det.enabled
    assert "disabled" in caplog.text.lower()
    res = det.check(100.0, "kb0")
    assert res.status == WindowStatus.UNKNOWN
    assert res.finding is None
