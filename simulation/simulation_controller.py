"""Qt worker thread that drives the :class:`SimulationEngine` in real time.

The GUI never runs the simulation on the main thread.  A
:class:`SimulationController` (a ``QThread`` subclass) owns the
:class:`SimulationEngine`, advances it according to wall-clock time multiplied
by the selected speed factor, and emits ``snapshot_ready`` / ``state_changed``
signals that the dashboard widgets connect to (queued connections).
"""
from __future__ import annotations

import threading
import time
from typing import Any

from PySide6.QtCore import QThread, Signal

from config.settings import DEFAULT_SIM_DT_S, DEFAULT_SIM_TICK_MS
from simulation.simulation_engine import SimulationEngine

STATE_STOPPED = "stopped"
STATE_RUNNING = "running"
STATE_PAUSED = "paused"


class SimulationController(QThread):
    """Thread-safe real-time simulation driver.

    Public slots (safe to call from the GUI thread):

    * :meth:`start_simulation`  - begin a fresh run (START)
    * :meth:`pause_simulation`  - freeze time (PAUSE)
    * :meth:`resume_simulation` - continue after pause (RESUME / START)
    * :meth:`stop_simulation`   - end the run and keep the log (STOP)
    * :meth:`reset_simulation`  - clear faults, controls, time and log (RESET)
    * :meth:`shutdown`          - stop the worker thread (application exit)

    Signals:
        snapshot_ready(object): a :class:`TwinSnapshot` after each tick / command
        state_changed(str): "running", "paused", "stopped" or "reset"
        log_updated(): the recorded time history changed (throttled while running)
        error_occurred(str): simulation halted because the cycle could not be solved
    """

    snapshot_ready = Signal(object)
    state_changed = Signal(str)
    log_updated = Signal()
    error_occurred = Signal(str)

    def __init__(
        self,
        engine: SimulationEngine | None = None,
        tick_ms: int = DEFAULT_SIM_TICK_MS,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.engine = engine or SimulationEngine()
        self.tick_ms = max(int(tick_ms), 10)
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._abort = False
        self._speed = 1.0

        self._state = STATE_STOPPED  # last reported state
        self._engine_running = False
        # pending commands
        self._cmd_start = False
        self._cmd_resume = False
        self._cmd_pause = False
        self._cmd_stop = False
        self._cmd_reset = False
        self._preview_dirty = False

    # ------------------------------------------------------------- properties
    @property
    def state(self) -> str:
        with self._lock:
            return self._state

    @property
    def speed(self) -> float:
        with self._lock:
            return self._speed

    def set_speed(self, speed: float) -> None:
        with self._lock:
            self._speed = float(min(max(speed, 0.1), 20.0))

    # -------------------------------------------------------------- GUI slots
    def start_simulation(self) -> None:
        """START: begin a new run, or resume if paused."""
        with self._lock:
            if self._state == STATE_PAUSED:
                self._cmd_resume = True
            else:
                self._cmd_start = True
        self._wake.set()

    def pause_simulation(self) -> None:
        with self._lock:
            if self._state == STATE_RUNNING:
                self._cmd_pause = True
        self._wake.set()

    def resume_simulation(self) -> None:
        with self._lock:
            if self._state == STATE_PAUSED:
                self._cmd_resume = True
        self._wake.set()

    def stop_simulation(self) -> None:
        with self._lock:
            self._cmd_stop = True
            self._cmd_pause = False
            self._cmd_resume = False
        self._wake.set()

    def reset_simulation(self) -> None:
        with self._lock:
            self._cmd_reset = True
            self._cmd_start = False
            self._cmd_resume = False
            self._cmd_pause = False
            self._cmd_stop = False
        self._wake.set()

    def shutdown(self) -> None:
        with self._lock:
            self._abort = True
        self._wake.set()
        self.wait(3000)

    # ------------------------------------------------------ control mutations
    def _mutate(self, fn) -> None:
        """Apply a control/fault change under the lock and request a preview."""
        with self._lock:
            fn(self.engine)
            self._preview_dirty = True
        self._wake.set()

    def set_controls(self, flight_preset: str | None = None, **changes: Any) -> None:
        """Thread-safe control update; the preview snapshot refreshes immediately."""
        self._mutate(lambda eng: eng.set_controls(flight_preset=flight_preset, **changes))

    def set_fault(self, fault: str, severity: float) -> None:
        self._mutate(lambda eng: eng.set_fault(fault, severity))

    def set_faults(self, faults: dict[str, float]) -> None:
        def apply(eng: SimulationEngine) -> None:
            eng.clear_faults()
            for fault, severity in faults.items():
                eng.set_fault(fault, severity)

        self._mutate(apply)

    def clear_faults(self) -> None:
        self._mutate(lambda eng: eng.clear_faults())

    # -------------------------------------------------------------- worker loop
    def run(self) -> None:  # noqa: D401 - QThread entry point
        last = time.perf_counter()
        last_log_emit = 0.0
        while True:
            with self._lock:
                if self._abort:
                    return
                cmd_start, self._cmd_start = self._cmd_start, False
                cmd_resume, self._cmd_resume = self._cmd_resume, False
                cmd_pause, self._cmd_pause = self._cmd_pause, False
                cmd_stop, self._cmd_stop = self._cmd_stop, False
                cmd_reset, self._cmd_reset = self._cmd_reset, False
                preview_dirty, self._preview_dirty = self._preview_dirty, False
                speed = self._speed
                state = self._state

            now = time.perf_counter()
            elapsed = min(now - last, 0.5)
            last = now
            snapshot = None
            new_state: str | None = None
            error: str | None = None
            log_changed = False

            with self._lock:
                if cmd_reset:
                    snapshot = self.engine.reset()
                    self._state = STATE_STOPPED
                    new_state = "reset"
                    log_changed = True
                elif cmd_stop:
                    self.engine.stop()
                    self._state = STATE_STOPPED
                    snapshot = self.engine.last_snapshot
                    new_state = STATE_STOPPED
                    log_changed = True
                elif cmd_start:
                    snapshot = self.engine.begin_run()
                    self._state = STATE_RUNNING
                    new_state = STATE_RUNNING
                    log_changed = True
                elif cmd_resume and self._state == STATE_PAUSED:
                    self.engine.resume()
                    self._state = STATE_RUNNING
                    new_state = STATE_RUNNING
                elif cmd_pause and self._state == STATE_RUNNING:
                    self.engine.pause()
                    self._state = STATE_PAUSED
                    snapshot = self.engine.last_snapshot
                    new_state = STATE_PAUSED
                    last = time.perf_counter()
                elif self._state == STATE_RUNNING:
                    sim_budget = elapsed * speed
                    steps = 0
                    while sim_budget > 1e-9 and self.engine.running and steps < 500:
                        step = min(sim_budget, self.engine.dt_s)
                        snapshot = self.engine.advance(step)
                        sim_budget -= step
                        steps += 1
                    if not self.engine.running and self.engine.last_error:
                        error = self.engine.last_error
                        self._state = STATE_STOPPED
                        new_state = STATE_STOPPED
                        log_changed = True
                    elif snapshot is not None:
                        log_changed = True
                elif preview_dirty:
                    try:
                        snapshot = self.engine.preview()
                    except Exception as exc:  # noqa: BLE001 - keep the worker alive
                        error = str(exc)

            if snapshot is not None:
                self.snapshot_ready.emit(snapshot)
            if new_state is not None and new_state != state:
                self.state_changed.emit(new_state)
            if error:
                self.error_occurred.emit(error)
            if log_changed:
                emit_now = time.perf_counter()
                if new_state is not None or emit_now - last_log_emit >= 0.4:
                    last_log_emit = emit_now
                    self.log_updated.emit()

            self._wake.wait(self.tick_ms / 1000.0)
            self._wake.clear()


def run_offline(engine: SimulationEngine, seconds: float, dt_s: float = DEFAULT_SIM_DT_S) -> int:
    """Drive a :class:`SimulationEngine` without Qt (used by scripts and tests)."""
    engine.begin_run()
    steps = int(round(seconds / dt_s))
    for _ in range(steps):
        if not engine.running:
            break
        engine.advance(dt_s)
    return len(engine.log)
