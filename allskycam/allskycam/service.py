# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Background fetching and shared state for the AllSkyCam plugin (ASC-020, ASC-050, ASC-060).

One :class:`AllSkyService` per plugin feeds every view (the sidebar page and the dock pane), so an
image is downloaded once however many places show it. Downloads run on a worker thread -- never the
UI thread, and holding no Qt object -- and at most one is in flight; a tick that arrives while one is
running is skipped.
"""

from __future__ import annotations

import copy
import itertools
import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any

from PySide6.QtCore import QObject, QTimer, Signal

from allskycam import cycle
from allskycam.buffer import FrameBuffer
from allskycam.client import AllSkyClient, AllSkyError
from allskycam.config import AllSkyConfig
from allskycam.cycle import CycleResult, run_cycle

logger = logging.getLogger(__name__)

# One fetch and one connection test at a time. Plain Python threads that never hold a Qt object: a
# QRunnable subclass is deleted by Qt on its pool thread, and a job referring to a PySide object could then
# tear that object's wrapper down on two threads at once, which corrupts the heap and aborts Galileo (the
# same fault fixed in Galileo's Library screens).
_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="allskycam")
_TOKENS = itertools.count(1)


class _Dispatcher(QObject):
    """Carries a finished job's result to the UI thread (a queued signal, since it is emitted from a worker
    thread) and calls that job's callback there, unless the service that started it has been destroyed."""

    finished = Signal(int, object)                  # token, result

    def __init__(self) -> None:
        super().__init__()
        self._pending: dict[int, tuple[QObject, Callable[[Any], None]]] = {}
        self._lock = threading.Lock()
        self.finished.connect(self._deliver)

    def add(self, owner: QObject, callback: Callable[[Any], None]) -> int:
        token = next(_TOKENS)
        with self._lock:
            self._pending[token] = (owner, callback)
        return token

    def _deliver(self, token: int, result: Any) -> None:
        from shiboken6 import isValid

        with self._lock:
            entry = self._pending.pop(token, None)
        if entry is not None and isValid(entry[0]):
            entry[1](result)


_dispatcher: _Dispatcher | None = None


def _run_in_background(owner: QObject, fn: Callable[[], Any], callback: Callable[[Any], None]) -> None:
    """Call *fn* on a worker thread and *callback(result)* on the UI thread. Call from the UI thread."""
    global _dispatcher
    if _dispatcher is None:                         # created on the UI thread, and lives as long as it
        _dispatcher = _Dispatcher()
    token = _dispatcher.add(owner, callback)
    finished = _dispatcher.finished

    def job() -> None:
        try:
            result = fn()
        except Exception as exc:  # never let a worker thread die silently
            logger.exception("AllSkyCam background job failed")
            result = CycleResult(cycle.ERROR, f"Unexpected error: {exc}")
        finished.emit(token, result)

    _EXECUTOR.submit(job)


class AllSkyService(QObject):
    frame_added = Signal(object)        # the new Frame
    status_changed = Signal(str)
    config_changed = Signal()
    test_finished = Signal(bool, str)   # (ok, message) from test_connection

    def __init__(
        self,
        settings: Any,
        site_provider: Callable[[], Any] | None = None,
        cycle_fn: Callable[..., CycleResult] = run_cycle,
    ) -> None:
        super().__init__()
        self._settings = settings
        self._site_provider = site_provider
        self._cycle_fn = cycle_fn
        self._config = AllSkyConfig.from_dict(settings.all())
        self.buffer = FrameBuffer(self._config.frame_count)
        self._known_url: str | None = None
        self._status = ""
        self._running = False
        self._busy = False
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.fetch_now)
        self._set_status(self._idle_status())

    # --- state ---------------------------------------------------------------------------

    @property
    def config(self) -> AllSkyConfig:
        return copy.copy(self._config)

    @property
    def status(self) -> str:
        return self._status

    @property
    def running(self) -> bool:
        return self._running

    def _set_status(self, text: str) -> None:
        self._status = text
        self.status_changed.emit(text)

    def _idle_status(self) -> str:
        if not self._config.configured:
            return "Not configured — enter your indi-allsky address under Options > AllSkyCam."
        return "Waiting for the first image…"

    # --- lifecycle -----------------------------------------------------------------------

    def start(self) -> None:
        """Begin fetching now and then every configured interval (a no-op if already running)."""
        if self._running:
            return
        self._running = True
        self._timer.start(self._config.interval_s * 1000)
        QTimer.singleShot(0, self.fetch_now)

    def stop(self) -> None:
        """Stop fetching. A download already in flight finishes but its result is discarded."""
        self._running = False
        self._timer.stop()

    def apply_config(self, config: AllSkyConfig) -> None:
        """Adopt and persist new options. A different server or camera starts the animation over."""
        old = self._config
        self._config = copy.copy(config)
        self._settings.update(self._config.to_dict())
        if (old.url, old.camera_id) != (config.url, config.camera_id):
            self.buffer.clear()
            self._known_url = None
        self.buffer.resize(config.frame_count)
        if self._running:
            self._timer.start(config.interval_s * 1000)
        self.config_changed.emit()
        if not config.configured:
            self._set_status(self._idle_status())
        elif self._running:
            self.fetch_now()

    def set_show_dock(self, visible: bool) -> None:
        """Remember whether the dock pane is open, without touching anything else."""
        if self._config.show_dock == visible:
            return
        self._config.show_dock = visible
        self._settings.set("show_dock", visible)
        self.config_changed.emit()

    # --- fetching ------------------------------------------------------------------------

    def fetch_now(self) -> None:
        if not self._running or self._busy:
            return
        if not self._config.configured:
            self._set_status(self._idle_status())
            return
        config = copy.copy(self._config)
        location = None
        if config.pause_daytime and self._site_provider is not None:
            try:
                location = self._site_provider()
            except Exception:
                logger.exception("Site-location provider failed")
        known = self._known_url
        self._busy = True
        cycle_fn = self._cycle_fn
        _run_in_background(self, lambda: cycle_fn(config, location, known), self._on_fetch_done)

    def _on_fetch_done(self, result: CycleResult) -> None:
        self._busy = False
        if not self._running:
            return
        now = datetime.now().astimezone().strftime("%H:%M:%S")
        if result.kind == cycle.FRAME and result.frame is not None:
            self._known_url = result.frame.url
            self.buffer.append(result.frame)
            self._set_status(f"Updated {now} — {len(self.buffer)} image(s) held")
            self.frame_added.emit(result.frame)
        elif result.kind == cycle.UNCHANGED:
            self._set_status(f"No new image at {now}")
        elif result.kind == cycle.PAUSED:
            self._set_status(result.message)
        else:
            self._set_status(f"Error at {now}: {result.message}")

    # --- connection test -----------------------------------------------------------------

    def test_connection(self, config: AllSkyConfig) -> None:
        """Try *config* once (not saved, not added to the animation) and report via ``test_finished``."""
        def _try() -> tuple[bool, str]:
            try:
                frame = AllSkyClient(config.url, config.camera_id).fetch_latest(None)
            except (AllSkyError, ValueError) as exc:
                return False, str(exc)
            except Exception as exc:  # noqa: BLE001 -- a pool thread must report, not die
                return False, f"Unexpected error: {exc}"
            if frame is None:
                return False, "indi-allsky returned no image."
            return True, f"Connected — received a {len(frame.data) / 1024:.0f} kB image."

        _run_in_background(self, _try, self._on_test_done)

    def _on_test_done(self, result: Any) -> None:
        if isinstance(result, tuple):
            self.test_finished.emit(*result)
        else:                                   # the last-resort CycleResult for an unexpected crash
            self.test_finished.emit(False, getattr(result, "message", "Test failed"))
