"""Asyncio keyboard monitor with a single event queue between readers and processor."""

from __future__ import annotations

import asyncio
import signal
from dataclasses import dataclass
from typing import Any

from keyhunt.config import KeyhuntConfig, load_config
from keyhunt.detector import DeviceDetectors
from keyhunt.devices import EV_KEY, DiscoveredDevice
from keyhunt.gate import DeviceGate
from keyhunt.logger import EventLogger
from keyhunt.response import ResponseEngine
from keyhunt.window import WindowDetector, WindowStatus


@dataclass(frozen=True)
class KeyDownEvent:
    """Normalized key-down event placed on the monitor queue."""

    device: DiscoveredDevice
    timestamp: float


class KeyboardMonitor:
    """Coordinates device readers, single event queue, detectors, and response engine."""

    def __init__(
        self,
        config: KeyhuntConfig,
        logger: EventLogger,
        gate: DeviceGate,
        window_detector: WindowDetector | None = None,
        response_engine: ResponseEngine | None = None,
    ) -> None:
        self.config = config
        self.logger = logger
        self.gate = gate
        self.window_detector = window_detector or WindowDetector(
            window_blacklist=config.window_blacklist,
            autotype_allowlist=config.autotype_allowlist,
        )
        self.response_engine = response_engine or ResponseEngine(
            config=config,
            logger=logger,
        )
        self.queue: asyncio.Queue[KeyDownEvent] = asyncio.Queue()
        self._detectors: dict[str, DeviceDetectors] = {}
        self._reader_tasks: dict[str, asyncio.Task[None]] = {}
        self._stop_event = asyncio.Event()

    def _get_detectors(self, device: DiscoveredDevice) -> DeviceDetectors:
        key = device.stable_key
        det = self._detectors.get(key)
        if det is None:
            det = DeviceDetectors(
                fast_mean_ms=self.config.fast_mean_ms,
                max_cv=self.config.max_cv,
                max_rate_per_sec=self.config.max_rate_per_sec,
                window_size=self.config.window_size,
            )
            self._detectors[key] = det
        return det

    def process_event(self, event: KeyDownEvent) -> list[Any]:
        """Process one KeyDownEvent through window check, detectors, and response engine."""
        if self.response_engine.should_drop_event(event.device):
            return []

        win_result = self.window_detector.check(event.timestamp, event.device)
        findings: list[Any] = []
        if win_result.status == WindowStatus.FLAG and win_result.finding is not None:
            findings.append(win_result.finding)

        exempt = win_result.status == WindowStatus.EXEMPT
        detectors = self._get_detectors(event.device)
        findings.extend(
            detectors.evaluate(event.timestamp, event.device, exempt_speed_timing=exempt)
        )

        for finding in findings:
            self.response_engine.handle_finding(finding, device_handle=event.device)
        return findings

    async def _device_reader(self, device: DiscoveredDevice) -> None:
        """Read key-down events from a single approved evdev device into self.queue."""
        handle = device.handle
        try:
            async for ev in handle.async_read_loop():
                if self._stop_event.is_set():
                    break
                if ev.type == EV_KEY and ev.value == 1:
                    await self.queue.put(
                        KeyDownEvent(device=device, timestamp=float(ev.timestamp()))
                    )
        except asyncio.CancelledError:
            raise
        except OSError:
            # Device disconnected; rescan loop will clean up and log DEVICE_REMOVED
            return

    def _start_reader(self, device: DiscoveredDevice) -> None:
        key = device.stable_key
        if key in self._reader_tasks and not self._reader_tasks[key].done():
            return
        self._reader_tasks[key] = asyncio.create_task(
            self._device_reader(device),
            name=f"keyhunt-reader-{key}",
        )

    def _stop_reader(self, key: str) -> None:
        task = self._reader_tasks.pop(key, None)
        if task is not None and not task.done():
            task.cancel()
        self._detectors.pop(key, None)

    async def _processor_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                event = await asyncio.wait_for(self.queue.get(), timeout=0.5)
            except asyncio.TimeoutError:
                continue
            try:
                self.process_event(event)
            finally:
                self.queue.task_done()

    async def _rescan_loop(self) -> None:
        while not self._stop_event.is_set():
            scan_res = self.gate.scan()
            for dev in scan_res.newly_approved:
                self._start_reader(dev)
            for key in scan_res.removed_keys:
                self._stop_reader(key)
            try:
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=self.config.rescan_interval_seconds,
                )
            except asyncio.TimeoutError:
                continue

    def reload(self) -> None:
        """Reload configuration from disk and promote newly approved devices."""
        new_cfg = load_config(self.config.config_path)
        self.config = new_cfg
        self.response_engine.config = new_cfg
        promoted = self.gate.reload_config(new_cfg)
        for dev in promoted:
            self._start_reader(dev)

    def stop(self) -> None:
        """Signal the monitor loops to stop."""
        self._stop_event.set()

    async def run(self) -> None:
        """Run the monitor event loop until stopped."""
        loop = asyncio.get_running_loop()
        if self.response_engine.schedule_fn is None:
            self.response_engine.schedule_fn = loop.call_later

        if hasattr(signal, "SIGHUP"):
            try:
                loop.add_signal_handler(signal.SIGHUP, self.reload)
            except (NotImplementedError, RuntimeError):
                pass

        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, self.stop)
            except (NotImplementedError, RuntimeError):
                pass

        processor = asyncio.create_task(self._processor_loop(), name="keyhunt-processor")
        rescanner = asyncio.create_task(self._rescan_loop(), name="keyhunt-rescan")
        try:
            await self._stop_event.wait()
        finally:
            processor.cancel()
            rescanner.cancel()
            for key in list(self._reader_tasks.keys()):
                self._stop_reader(key)
            await asyncio.gather(processor, rescanner, return_exceptions=True)
