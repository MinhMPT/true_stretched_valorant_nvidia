from __future__ import annotations

import time
import tkinter as tk
from dataclasses import dataclass
from typing import Callable, Dict, Optional, Tuple


def linear(t: float) -> float:
    return max(0.0, min(1.0, float(t)))


def ease_out_cubic(t: float) -> float:
    u = 1.0 - max(0.0, min(1.0, float(t)))
    return 1.0 - u * u * u


def ease_out_fluent(t: float) -> float:
    u = 1.0 - max(0.0, min(1.0, float(t)))
    return 1.0 - u * u * u * u


def ease_in_out_cubic(t: float) -> float:
    x = max(0.0, min(1.0, float(t)))
    if x < 0.5:
        return 4.0 * x * x * x
    return 1.0 - ((-2.0 * x + 2.0) ** 3) / 2.0


def ease_out_back_subtle(t: float) -> float:
    x = max(0.0, min(1.0, float(t)))
    s = 0.8
    u = x - 1.0
    return 1.0 + u * u * ((s + 1.0) * u + s)


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def hex_to_rgb(color: str) -> Tuple[int, int, int]:
    c = (color or "#000000").strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6:
        return (0, 0, 0)
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))


def rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    r = max(0, min(255, int(round(rgb[0]))))
    g = max(0, min(255, int(round(rgb[1]))))
    b = max(0, min(255, int(round(rgb[2]))))
    return f"#{r:02X}{g:02X}{b:02X}"


def lerp_color(c1: str, c2: str, t: float) -> str:
    clamped = max(0.0, min(1.0, float(t)))
    if clamped <= 0.0:
        return c1
    if clamped >= 1.0:
        return c2
    r1, g1, b1 = hex_to_rgb(c1)
    r2, g2, b2 = hex_to_rgb(c2)
    return rgb_to_hex((lerp(r1, r2, clamped), lerp(g1, g2, clamped), lerp(b1, b2, clamped)))


@dataclass
class _AnimationTask:
    key: str
    start_time: float
    duration_s: float
    on_frame: Callable[[float], None]
    easing: Callable[[float], float]
    on_complete: Optional[Callable[[], None]] = None
    loop: bool = False
    continuous: bool = False
    on_tick: Optional[Callable[[float], bool]] = None
    last_time: float = 0.0


class AnimationEngine:
    """Single-loop ~100 FPS animation scheduler with cancellable keyed transitions."""

    def __init__(self, root: tk.Misc, enabled: bool = True, frame_ms: int = 10) -> None:
        self.root = root
        self.enabled = bool(enabled)
        self.frame_ms = max(8, int(frame_ms))
        self._tasks: Dict[str, _AnimationTask] = {}
        self._after_id: Optional[str] = None
        self._destroyed = False

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = bool(enabled)
        if not self.enabled:
            # Snap finite animations to their final state and stop loops
            pending = list(self._tasks.values())
            self._tasks.clear()
            self._stop_timer()
            for task in pending:
                if task.loop:
                    continue
                if task.continuous and task.on_tick is not None:
                    self._safe_call(task.on_tick, 1.0)
                    continue
                self._safe_call(task.on_frame, 1.0)
                if task.on_complete:
                    self._safe_call(task.on_complete)

    def is_running(self, key: str) -> bool:
        return key in self._tasks

    def animate(
        self,
        key: str,
        duration_ms: float,
        on_frame: Callable[[float], None],
        easing: Callable[[float], float] = ease_out_fluent,
        on_complete: Optional[Callable[[], None]] = None,
    ) -> None:
        if self._destroyed:
            return
        # Replacing an active task with the same key cancels the old one cleanly
        self._tasks.pop(key, None)

        if not self.enabled or duration_ms <= 0:
            self._safe_call(on_frame, 1.0)
            if on_complete:
                self._safe_call(on_complete)
            return

        now = time.perf_counter()
        self._tasks[key] = _AnimationTask(
            key=key,
            start_time=now,
            duration_s=duration_ms / 1000.0,
            on_frame=on_frame,
            easing=easing,
            on_complete=on_complete,
            loop=False,
        )
        # Render initial frame right away for responsive feel
        self._safe_call(on_frame, easing(0.0))
        self._ensure_timer()

    def animate_loop(
        self,
        key: str,
        period_ms: float,
        on_frame: Callable[[float], None],
    ) -> None:
        if self._destroyed:
            return
        self._tasks.pop(key, None)
        if not self.enabled or period_ms <= 0:
            self._safe_call(on_frame, 0.35)
            return
        self._tasks[key] = _AnimationTask(
            key=key,
            start_time=time.perf_counter(),
            duration_s=period_ms / 1000.0,
            on_frame=on_frame,
            easing=linear,
            loop=True,
        )
        self._safe_call(on_frame, 0.0)
        self._ensure_timer()

    def animate_continuous(
        self,
        key: str,
        on_tick: Callable[[float], bool],
    ) -> None:
        """Run a delta-time continuous task until on_tick(dt) returns False."""
        if self._destroyed:
            return
        self._tasks.pop(key, None)
        if not self.enabled:
            self._safe_call(on_tick, 1.0)
            return
        now = time.perf_counter()
        self._tasks[key] = _AnimationTask(
            key=key,
            start_time=now,
            duration_s=0.0,
            on_frame=lambda _u: None,
            easing=linear,
            continuous=True,
            on_tick=on_tick,
            last_time=now,
        )
        self._ensure_timer()

    def cancel(self, key: str) -> None:
        self._tasks.pop(key, None)
        if not self._tasks:
            self._stop_timer()

    def cancel_all(self) -> None:
        self._tasks.clear()
        self._stop_timer()

    def shutdown(self) -> None:
        self._destroyed = True
        self.cancel_all()

    def _ensure_timer(self) -> None:
        if self._after_id is not None or self._destroyed:
            return
        try:
            if not self.root.winfo_exists():
                self._destroyed = True
                return
            self._after_id = self.root.after(self.frame_ms, self._tick)
        except tk.TclError:
            self._destroyed = True
            self._after_id = None

    def _stop_timer(self) -> None:
        if self._after_id is not None:
            try:
                self.root.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None

    def _safe_call(self, fn: Callable, *args) -> None:
        try:
            fn(*args)
        except tk.TclError:
            pass

    def _tick(self) -> None:
        self._after_id = None
        if self._destroyed:
            self._tasks.clear()
            return
        try:
            if not self.root.winfo_exists():
                self._destroyed = True
                self._tasks.clear()
                return
        except tk.TclError:
            self._destroyed = True
            self._tasks.clear()
            return

        now = time.perf_counter()
        completed = []
        # Snapshot keys so callbacks may safely add/cancel animations mid-tick
        for key in list(self._tasks.keys()):
            task = self._tasks.get(key)
            if task is None:
                continue
            if task.continuous and task.on_tick is not None:
                dt = max(0.001, min(0.05, now - task.last_time))
                task.last_time = now
                try:
                    keep = bool(task.on_tick(dt))
                except tk.TclError:
                    keep = False
                if not keep and self._tasks.get(key) is task:
                    self._tasks.pop(key, None)
                continue
            elapsed = now - task.start_time
            if task.loop:
                progress = (elapsed / task.duration_s) % 1.0
                self._safe_call(task.on_frame, task.easing(progress))
            else:
                raw_t = min(1.0, elapsed / task.duration_s)
                eased = task.easing(raw_t)
                self._safe_call(task.on_frame, eased)
                if raw_t >= 1.0 and self._tasks.get(key) is task:
                    completed.append(task)

        for task in completed:
            if self._tasks.get(task.key) is task:
                self._tasks.pop(task.key, None)
            if task.on_complete:
                self._safe_call(task.on_complete)

        if self._tasks and not self._destroyed:
            self._ensure_timer()
