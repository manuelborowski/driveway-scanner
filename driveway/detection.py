"""Recognize a car that leaves or returns, from the signal of its BLE tag at the two scanners.

Scanner 1 is at the front corner of the house and scanner 2 at the back corner, facing each other. Between the road
and scanner 1 (area B) a tag is behind scanner 1, so scanner 2 receives it better there. A return is recognized where
the two signals cross in that area. A tag that leaves can be out of range before they cross, so leaving is recognized
when both signals fade after the tag passed scanner 1. They also fade beyond scanner 2, but then it passed that one last.
"""

from collections import deque
from statistics import median

# Signal of a tag right at a scanner, if nothing is known about the tag yet. The other levels are relative to it.
DEFAULT_PEAK = -54
# At least this strong when passing scanner 1. Lower for scanner 2, so that passing that one is never missed:
# otherwise a car that goes back to the garage could look like one that leaves.
PASSED_1 = -11
PASSED_2 = -16
# Both signals are weaker than this after leaving. Between the scanners, scanner 2 receives more.
LEAVING_1 = -31
LEAVING_2 = -23
# Weaker signals say nothing about the position.
RETURNING_1 = -27
RETURNING_2 = -34

WINDOW_SECONDS = 4
MARGIN = 3
PASS_SECONDS = 30
# The first strong beacon of scanner 1 can come while the other signals are still weak.
FADE_SECONDS = 2
# A car that waits at the road is not away yet, and its signal goes up and down. It can only return after it was weak this long.
AWAY_SECONDS = 15
HISTORY_SECONDS = 60
SILENT = -105
NEVER = float("-inf")


class TagDetector:
    """Follows one tag. `home` is False between leaving and returning."""

    def __init__(self, home: bool = True, peak: float = DEFAULT_PEAK) -> None:
        self.home = home
        self.peak = peak
        # Time, scanner and RSSI of the last minute.
        self.history: deque[tuple[float, int, int]] = deque()
        # When the tag last passed each scanner since it returned, and its strongest signal there.
        self._passed = {1: NEVER, 2: NEVER}
        self._peaks = {1: SILENT, 2: SILENT}
        # When it left, when scanner 1 last received it well since then, and whether it has been away long enough to return.
        self._left = self._near = NEVER
        self._away = False

    def _level(self, scanner: int, now: float) -> float:
        values = [rssi for time, number, rssi in self.history if number == scanner and time > now - WINDOW_SECONDS]
        return median(values) if values else SILENT

    def peaks(self) -> tuple[int, int]:
        """The strongest signal when the tag last passed each scanner. It can have stopped on the driveway in between."""
        return self._peaks[1], self._peaks[2]

    def add(self, scanner: int, rssi: int, now: float) -> str | None:
        """Add a received beacon. Returns "leaving", "returning", "home" for a return that was missed, or None."""
        self.history.append((now, scanner, rssi))
        while self.history[0][0] <= now - HISTORY_SECONDS:
            self.history.popleft()
        if rssi >= self.peak + (PASSED_1 if scanner == 1 else PASSED_2):
            same_pass = now - self._passed[scanner] < PASS_SECONDS
            self._peaks[scanner] = max(rssi, self._peaks[scanner]) if same_pass else rssi
            self._passed[scanner] = now
        level_1, level_2 = self._level(1, now), self._level(2, now)
        if self.home:
            # Silence is not a weak signal: a scanner can miss some beacons of a tag nearby.
            if (self._passed[1] > self._passed[2] > NEVER and FADE_SECONDS < now - self._passed[1] < PASS_SECONDS
                    and SILENT < level_1 <= self.peak + LEAVING_1 and SILENT < level_2 < self.peak + LEAVING_2):
                self.home = self._away = False
                self._left = self._near = now
                return "leaving"
            return None
        if now - self._near > AWAY_SECONDS:
            self._away = True
        if level_1 > self.peak + LEAVING_1:
            self._near = now
        if (self._away and level_1 >= level_2 + MARGIN and level_1 >= self.peak + RETURNING_1
                and level_2 >= self.peak + RETURNING_2):
            self.home = True
            # It has to pass both scanners again to leave. Otherwise a car that drives in could look like one that leaves.
            self._passed = {1: NEVER, 2: NEVER}
            return "returning"
        if self._passed[2] > self._passed[1] > max(self._left, now - HISTORY_SECONDS):
            self.home = True
            return "home"
        return None
