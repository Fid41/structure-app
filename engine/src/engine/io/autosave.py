"""Debounced autosave timer (spec 08 §2, step 2).

A save runs `AUTOSAVE_DELAY_s` after the last edit. Continuous editing would keep pushing
it back, so a save is also forced `AUTOSAVE_MAX_WAIT_s` after the first unsaved edit: work
lost in a crash stays a few seconds at most. Saving itself is the caller's function.
"""

import threading
from collections.abc import Callable

AUTOSAVE_DELAY_s = 3.0  # spec 08 §2: ~3 s after the last edit
AUTOSAVE_MAX_WAIT_s = 5.0  # engine choice (unit 3.2): cap under continuous editing


class AutosaveTimer:
    """Calls `save` once edits pause. `save` runs on a timer thread; it must take its own lock."""

    def __init__(
        self,
        save: Callable[[], None],
        delay_s: float = AUTOSAVE_DELAY_s,
        max_wait_s: float = AUTOSAVE_MAX_WAIT_s,
        monotonic: Callable[[], float] | None = None,
    ) -> None:
        import time

        self._save = save
        self.delay_s = delay_s
        self.max_wait_s = max_wait_s
        self._monotonic = monotonic or time.monotonic
        self._guard = threading.Lock()
        self._timer: threading.Timer | None = None
        self._first_edit_at: float | None = None

    def edited(self) -> None:
        """Restart the countdown (never later than max wait after the first unsaved edit)."""
        with self._guard:
            now = self._monotonic()
            if self._first_edit_at is None:
                self._first_edit_at = now
            wait_s = min(self.delay_s, self._first_edit_at + self.max_wait_s - now)
            self._start(max(wait_s, 0.0))

    def retry(self) -> None:
        """Try again after the normal delay (the last save failed)."""
        with self._guard:
            self._start(self.delay_s)

    def cancel(self) -> None:
        """Stop the countdown; the caller saves (flush) or drops the changes (close)."""
        with self._guard:
            if self._timer is not None:
                self._timer.cancel()
            self._timer = None
            self._first_edit_at = None

    @property
    def pending(self) -> bool:
        with self._guard:
            return self._timer is not None

    def _start(self, wait_s: float) -> None:
        if self._timer is not None:
            self._timer.cancel()
        self._timer = threading.Timer(wait_s, self._fire)
        self._timer.daemon = True
        self._timer.start()

    def _fire(self) -> None:
        with self._guard:
            if self._timer is None or threading.current_thread() is not self._timer:
                return  # cancelled or replaced after it started
            self._timer = None
            self._first_edit_at = None
        self._save()
