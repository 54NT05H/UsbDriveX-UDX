"""Tests for keyhunt.detector."""

from keyhunt.detector import (
    DeviceDetectors,
    Finding,
    RateDetector,
    SpeedDetector,
    TimingDetector,
)


def _feed_gaps(detector, gaps_ms: list[float], start: float = 1000.0, device: str = "kb0") -> list[Finding]:
    ts = start
    findings: list[Finding] = []
    f = detector.process(ts, device)
    if f is not None:
        findings.append(f)
    for gap in gaps_ms:
        ts += gap / 1000.0
        f = detector.process(ts, device)
        if f is not None:
            findings.append(f)
    return findings


def test_human_irregular_typing_not_flagged() -> None:
    gaps = [120, 85, 210, 95, 140, 175, 65, 230, 110, 130, 90, 160, 105, 195]
    det = DeviceDetectors(fast_mean_ms=25.0, max_cv=0.25, max_rate_per_sec=25, window_size=10)
    ts = 100.0
    all_findings: list[Finding] = []
    all_findings.extend(det.evaluate(ts, "kb0"))
    for gap in gaps:
        ts += gap / 1000.0
        all_findings.extend(det.evaluate(ts, "kb0"))
    assert all_findings == []


def test_uniform_5ms_gaps_flagged() -> None:
    speed = SpeedDetector(fast_mean_ms=25.0, window_size=10)
    timing = TimingDetector(fast_mean_ms=25.0, max_cv=0.25, window_size=10)
    gaps = [5.0] * 10
    assert len(_feed_gaps(speed, gaps)) == 1
    assert len(_feed_gaps(timing, gaps)) == 1


def test_fast_but_jittered_typing_not_flagged_by_timing() -> None:
    timing = TimingDetector(fast_mean_ms=25.0, max_cv=0.25, window_size=10)
    # Mean is 15ms (<25ms), but gaps vary wildly between 2ms and 28ms -> high CV (>0.25)
    gaps = [2.0, 28.0, 3.0, 27.0, 4.0, 26.0, 2.0, 28.0, 3.0, 27.0]
    findings = _feed_gaps(timing, gaps)
    assert findings == []


def test_burst_above_max_rate_flagged() -> None:
    rate = RateDetector(max_rate_per_sec=10)
    # 11 key-downs in 0.2s -> exceeds 10/sec
    gaps = [20.0] * 10
    findings = _feed_gaps(rate, gaps)
    assert len(findings) == 1
    assert findings[0].kind == "RATE"


def test_one_attack_produces_one_finding_per_window() -> None:
    speed = SpeedDetector(fast_mean_ms=25.0, window_size=10)
    # 15 gaps of 5ms: triggers once at gap 10, resets, then 5 remaining gaps < 10 -> only 1 finding
    gaps = [5.0] * 15
    findings = _feed_gaps(speed, gaps)
    assert len(findings) == 1


def test_full_window_required_before_timing_judges() -> None:
    timing = TimingDetector(fast_mean_ms=25.0, max_cv=0.25, window_size=10)
    # Only 9 gaps (10 key-downs) -> window not full yet
    gaps = [5.0] * 9
    assert _feed_gaps(timing, gaps) == []


def test_exempt_suppresses_speed_and_timing() -> None:
    det = DeviceDetectors(fast_mean_ms=25.0, max_cv=0.25, max_rate_per_sec=100, window_size=10)
    ts = 100.0
    findings: list[Finding] = []
    findings.extend(det.evaluate(ts, "kb0", exempt_speed_timing=True))
    for _ in range(12):
        ts += 0.005
        findings.extend(det.evaluate(ts, "kb0", exempt_speed_timing=True))
    assert findings == []
