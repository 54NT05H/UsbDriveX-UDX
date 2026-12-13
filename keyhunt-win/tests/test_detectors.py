"""Tests for keyhunt.core.detectors."""

from keyhunt.core.detectors import (
    DeviceDetectors,
    Finding,
    RateDetector,
    SpeedDetector,
    TimingDetector,
)


def _feed(detector, gaps_ms: list[float], start: float = 100.0) -> list[Finding]:
    ts = start
    out: list[Finding] = []
    f = detector.process(ts, "dev0")
    if f is not None:
        out.append(f)
    for g in gaps_ms:
        ts += g / 1000.0
        f = detector.process(ts, "dev0")
        if f is not None:
            out.append(f)
    return out


def test_human_irregular_typing_not_flagged() -> None:
    gaps = [120, 85, 210, 95, 140, 175, 65, 230, 110, 130, 90, 160, 105, 195]
    det = DeviceDetectors(fast_mean_ms=35.0, max_cv=0.25, max_rate_per_sec=25, window_size=10)
    ts = 100.0
    findings: list[Finding] = []
    findings.extend(det.evaluate(ts, "dev0"))
    for g in gaps:
        ts += g / 1000.0
        findings.extend(det.evaluate(ts, "dev0"))
    assert findings == []


def test_uniform_5ms_gaps_flagged() -> None:
    assert len(_feed(SpeedDetector(35.0, 10), [5.0] * 10)) == 1
    assert len(_feed(TimingDetector(35.0, 0.25, 10), [5.0] * 10)) == 1


def test_fast_but_jittered_typing_not_flagged_by_timing() -> None:
    timing = TimingDetector(fast_mean_ms=35.0, max_cv=0.25, window_size=10)
    gaps = [2.0, 28.0, 3.0, 27.0, 4.0, 26.0, 2.0, 28.0, 3.0, 27.0]
    assert _feed(timing, gaps) == []


def test_burst_above_max_rate_flagged() -> None:
    rate = RateDetector(max_rate_per_sec=10)
    findings = _feed(rate, [20.0] * 10)
    assert len(findings) == 1
    assert findings[0].kind == "RATE"


def test_one_attack_produces_one_finding() -> None:
    speed = SpeedDetector(fast_mean_ms=35.0, window_size=10)
    assert len(_feed(speed, [5.0] * 15)) == 1


def test_full_window_required_before_timing_judges() -> None:
    timing = TimingDetector(fast_mean_ms=35.0, max_cv=0.25, window_size=10)
    assert _feed(timing, [5.0] * 9) == []
