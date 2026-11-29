"""CPU rates for every Claude process, so the dashboard can say which are working.

"Is it still working?" is answered mostly by a CPU rate, and a rate needs two
readings separated by time. A request cannot wait 30 seconds for one, so a
background thread takes a reading every few seconds and every request reads the
answer it has already computed. Before the first pair exists, rows say
`unknown` and offer no button — which is the correct thing to show for the
first half-minute after a restart.
"""

from __future__ import annotations

import threading
import time

from concierge.claude import sessions

# Fast enough that a reap shows up on the next poll, slow enough that the
# dashboard is not itself a load on the machine it exists to relieve. One poll
# is a /proc scan plus one `tmux capture-pane` per pane — milliseconds.
SAMPLE_SECONDS = 5.0
# A rate over less than this is noise: an idle REPL's polling loop is bursty at
# second resolution, and a burst read as 3 ticks/s would show as "running".
MIN_WINDOW_SECONDS = 20.0
# And a rate is measured over the SHORTEST honest window, not the longest.
# Measured 2026-09-04: a session that had just finished a 33-second turn still
# averaged 7.3 ticks/s over a 150-second window and read as running for two
# minutes after it stopped. Taking the newest reading that is at least
# MIN_WINDOW old instead means a finished session settles to idle in about
# half a minute. MAX is only a sanity bound now — a gap larger than this means
# the sampler stalled and there is no rate worth reporting.
MAX_WINDOW_SECONDS = 150.0



class Sampler:
    """Rolling CPU readings for every Claude process, one thread, no locks held
    across a syscall."""

    def __init__(self, interval: float = SAMPLE_SECONDS) -> None:
        self.interval = interval
        self._history: dict[int, list[tuple[float, int]]] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()

    def sample(self, *, now: float | None = None) -> None:
        now = now or time.time()
        seen = set()
        for proc in sessions.scan().values():
            if not sessions.is_claude(proc):
                continue
            seen.add(proc.pid)
            with self._lock:
                series = self._history.setdefault(proc.pid, [])
                if series and proc.ticks < series[-1][1]:
                    # The counter went backwards, so the pid was recycled under
                    # us. Throw the history away rather than reporting a rate
                    # computed across two different processes.
                    series.clear()
                series.append((now, proc.ticks))
                cutoff = now - MAX_WINDOW_SECONDS - self.interval
                while len(series) > 2 and series[0][0] < cutoff:
                    series.pop(0)
        with self._lock:
            for pid in set(self._history) - seen:
                del self._history[pid]

    def rates(self, *, now: float | None = None) -> dict[int, float]:
        """Ticks per second per pid, omitting any pid we cannot answer for.

        Omission is the point: `sessions.classify` turns a missing rate into
        `unknown`, which shows no reap button. Reporting a bad number instead
        would show one.
        """
        now = now or time.time()
        out: dict[int, float] = {}
        with self._lock:
            history = {pid: list(series) for pid, series in self._history.items()}
        for pid, series in history.items():
            if len(series) < 2:
                continue
            newest_at, newest = series[-1]
            # The NEWEST reading old enough to give a smooth rate. Going
            # further back only drags a finished turn's CPU burst into the
            # average and keeps the session showing as running.
            baseline = None
            for at, ticks in reversed(series):
                if MIN_WINDOW_SECONDS <= newest_at - at <= MAX_WINDOW_SECONDS:
                    baseline = (at, ticks)
                    break
            if baseline is None:
                continue
            elapsed = newest_at - baseline[0]
            if elapsed <= 0 or newest < baseline[1]:
                continue
            if now - newest_at > MAX_WINDOW_SECONDS:
                continue  # the sampler thread has stopped or stalled
            out[pid] = (newest - baseline[1]) / elapsed
        return out

    def run_forever(self) -> None:
        while not self._stop.is_set():
            try:
                self.sample()
            except Exception:  # noqa: BLE001 - a bad tick must not kill the thread
                pass
            self._stop.wait(self.interval)

    def start(self) -> threading.Thread:
        thread = threading.Thread(target=self.run_forever, daemon=True, name="sampler")
        thread.start()
        return thread

    def stop(self) -> None:
        self._stop.set()
