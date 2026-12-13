"""Tests for keyhunt.core.focus (mocked Win32 provider)."""

from keyhunt.core.focus import FocusChecker, FocusStatus


class FakeClock:
    def __init__(self, now: float = 10.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, sec: float) -> None:
        self.now += sec


def test_focus_ok_flag_exempt_and_caching() -> None:
    calls = 0
    current = "notepad.exe"

    def provider() -> str | None:
        nonlocal calls
        calls += 1
        return current

    clock = FakeClock()
    checker = FocusChecker(
        window_blacklist=["cmd.exe", "powershell.exe"],
        autotype_allowlist=["KeePassXC.exe"],
        process_provider=provider,
        clock=clock,
        poll_interval_seconds=0.25,
    )

    res1 = checker.check(100.0, "dev0")
    assert res1.status == FocusStatus.OK
    assert calls == 1

    # Within 250 ms, cached value is returned without calling provider
    current = "cmd.exe"
    clock.advance(0.10)
    res2 = checker.check(100.1, "dev0")
    assert res2.status == FocusStatus.OK
    assert calls == 1

    # After 250 ms, provider is polled again
    clock.advance(0.20)
    res3 = checker.check(100.3, "dev0")
    assert res3.status == FocusStatus.FLAG
    assert res3.finding is not None
    assert calls == 2

    # Allowlisted autotype process returns EXEMPT
    current = "KeePassXC.exe"
    clock.advance(0.30)
    res4 = checker.check(100.6, "dev0")
    assert res4.status == FocusStatus.EXEMPT
    assert res4.finding is None


def test_focus_unavailable_returns_ok() -> None:
    checker = FocusChecker(
        window_blacklist=["cmd.exe"],
        process_provider=lambda: None,
    )
    res = checker.check(100.0, "dev0")
    assert res.status == FocusStatus.OK
    assert res.finding is None
