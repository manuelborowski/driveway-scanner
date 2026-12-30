"""Recognize a car that leaves or returns, from the signal of its BLE tag at the two scanners.

Scanner 1 is at the front corner of the house and scanner 2 at the back corner, facing each other. Between the road
and scanner 1 (area B) a tag is behind scanner 1, so scanner 2 receives it better there. The events are recognized
where the two signals cross in that area. They also cross between the scanners and beyond scanner 2, so the order in
which the tag passed the scanners and the strength of the signal decide which crossing it is.
"""

from collections import deque
from statistics import median

# Signal of a tag right at a scanner, if nothing is known about the tag yet. The other levels are relative to it.
DEFAULT_PEAK = -54
# At least this strong when passing scanner 1. Lower for scanner 2, so that passing that one is never missed:
# otherwise a car that goes back to the garage could look like one that leaves.
PASSED_1 = -11
PASSED_2 = -16
# Between the scanners, scanner 2 receives more than this.
IN_AREA_B_MAX = -23
# Weaker signals say nothing about the position.
RETURNING_1 = -27
RETURNING_2 = -34

WINDOW_SECONDS = 4
MARGIN = 3
PASS_SECONDS = 30
HISTORY_SECONDS = 60
SILENT = -105


class TagDetector:
    """Follows one tag. `home` is False between leaving and returning."""

    def __init__(self, home: bool = True, peak: float = DEFAULT_PEAK) -> None:
        self.home = home
        self.peak = peak
        # Time, scanner and RSSI of the last minute.
        self.history: deque[tuple[float, int, int]] = deque()
        self._passed = {1: float("-inf"), 2: float("-inf")}

    def _level(self, scanner: int, now: float) -> float:
        values = [rssi for time, number, rssi in self.history if number == scanner and time > now - WINDOW_SECONDS]
        return median(values) if values else SILENT

    def peaks(self) -> tuple[int, int]:
        """The strongest signal at each scanner in the last minute."""
        return tuple(max((rssi for _, number, rssi in self.history if number == scanner), default=SILENT) for scanner in (1, 2))

    def add(self, scanner: int, rssi: int, now: float) -> str | None:
        """Add a received beacon. Returns "leaving", "returning", "home" for a return that was missed, or None."""
        self.history.append((now, scanner, rssi))
        while self.history[0][0] <= now - HISTORY_SECONDS:
            self.history.popleft()
        if rssi >= self.peak + (PASSED_1 if scanner == 1 else PASSED_2):
            self._passed[scanner] = now
        level_1, level_2 = self._level(1, now), self._level(2, now)
        if self.home:
            if (self._passed[1] > self._passed[2] and now - self._passed[1] < PASS_SECONDS
                    and level_1 + MARGIN <= level_2 < self.peak + IN_AREA_B_MAX):
                self.home = False
                return "leaving"
        elif level_1 >= level_2 + MARGIN and level_1 >= self.peak + RETURNING_1 and level_2 >= self.peak + RETURNING_2:
            self.home = True
            return "returning"
        elif self._passed[2] > self._passed[1] > now - HISTORY_SECONDS:
            self.home = True
            return "home"
        return None
