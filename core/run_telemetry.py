"""Shared monotonic active-time telemetry tracker for independent bot workers."""
from __future__ import annotations

import threading
import time
import uuid


class RunTelemetryTracker:
    """Tracks per-run monotonic active elapsed time, unique processed units, and ETA.

    Elapsed excludes paused, needs_review, stopping, and terminal periods so
    controller snapshots match the UI RunClock 1:1.
    """

    def __init__(self, clock_fn=None) -> None:
        self._now = clock_fn or time.monotonic
        self._lock = threading.RLock()
        self._run_id: str | None = None
        self._status: str = 'offline'
        self._processed: int = 0
        self._total: int | None = None
        self._counted_keys: set[str] = set()
        self._durations: list[float] = []
        self._active_elapsed: float = 0.0
        self._active_since: float | None = None

    @property
    def run_id(self) -> str | None:
        with self._lock:
            return self._run_id

    def _active_elapsed_locked(self, now: float | None = None) -> float:
        cur = self._now() if now is None else now
        if self._status == 'running' and self._active_since is not None:
            return self._active_elapsed + max(0.0, cur - self._active_since)
        return self._active_elapsed

    def start_new_run(self, status: str = 'preparing', total: int | None = None) -> str:
        with self._lock:
            now = self._now()
            self._run_id = uuid.uuid4().hex
            self._status = str(status or 'preparing')
            self._processed = 0
            self._total = int(total) if total is not None and int(total) >= 0 else None
            self._counted_keys = set()
            self._durations = []
            self._active_elapsed = 0.0
            self._active_since = now if self._status == 'running' else None
            return self._run_id

    def set_status(self, status: str, run_id: str | None = None) -> bool:
        with self._lock:
            if run_id is not None and run_id != self._run_id:
                return False
            if self._run_id is None:
                return False
            now = self._now()
            target = str(status or self._status)
            if self._status == 'running' and target != 'running':
                self._active_elapsed = self._active_elapsed_locked(now)
                self._active_since = None
            elif self._status != 'running' and target == 'running':
                self._active_since = now
            self._status = target
            return True

    def set_total(self, total: int | None, run_id: str | None = None) -> bool:
        with self._lock:
            if run_id is not None and run_id != self._run_id:
                return False
            if total is None:
                self._total = None
            else:
                val = max(0, int(total))
                self._total = val
            return True

    def begin_unit(self, run_id: str | None = None) -> float | None:
        with self._lock:
            if run_id is not None and run_id != self._run_id:
                return None
            return self._active_elapsed_locked()

    def complete_unit(
        self,
        unit_key: str,
        unit_start_elapsed: float | None = None,
        run_id: str | None = None,
    ) -> bool:
        with self._lock:
            if run_id is not None and run_id != self._run_id:
                return False
            if self._run_id is None:
                return False
            key = str(unit_key or f'unit-{self._processed}')
            if key in self._counted_keys:
                return False
            self._counted_keys.add(key)
            self._processed += 1
            if unit_start_elapsed is not None:
                dur = max(0.0, self._active_elapsed_locked() - float(unit_start_elapsed))
                self._durations.append(dur)
                if len(self._durations) > 20:
                    self._durations = self._durations[-20:]
            return True

    def payload(self, run_id: str | None = None) -> dict | None:
        with self._lock:
            if self._run_id is None or (run_id is not None and run_id != self._run_id):
                return None
            elapsed = round(max(0.0, self._active_elapsed_locked()), 2)
            remaining: float | None = None
            if self._status in ('stopped', 'failed'):
                remaining = None
            elif self._status == 'completed':
                remaining = 0.0 if self._total is not None else None
            elif self._total is not None:
                if self._processed >= self._total:
                    remaining = 0.0
                elif self._durations:
                    avg = sum(self._durations) / len(self._durations)
                    remaining = round(max(0.0, avg * (self._total - self._processed)), 1)
            return {
                'run_id': self._run_id,
                'processed': int(self._processed),
                'total': self._total,
                'elapsed_seconds': elapsed,
                'remaining_seconds': remaining,
            }
