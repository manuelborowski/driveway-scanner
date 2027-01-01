"""Calibration: received beacons and the car's position as marked on the calibrate page."""

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from driveway.database import connect_db
from driveway.schemas import CalibrationMark, CalibrationRecording
from driveway.state import received_beacons, received_beacons_lock

logger = logging.getLogger("driveway.calibration")

# Recording ends this long after the start, in case it is not stopped on the page.
MAX_RECORDING = timedelta(hours=2)
LATEST_BEACONS = 20
# From the garage to the road.
POSITIONS = ["E", "D-E", "D", "C-D", "C", "B-C", "B", "A-B", "A"]
# A trip has no longer pause between two buttons.
MAX_PAUSE = timedelta(minutes=5)


def _timestamp(age_ms: int = 0, add: timedelta = timedelta()) -> str:
    """The UTC time of something that happened this long ago. The fixed format can be compared as text."""
    return (datetime.now(timezone.utc) - timedelta(milliseconds=age_ms) + add).isoformat(timespec="milliseconds")


def record_calibration_beacon(beacon: dict[str, Any]) -> None:
    """Store a received beacon, while recording."""
    received_at = _timestamp()
    with connect_db() as db:
        db.execute("""
            INSERT INTO calibration_beacons(received_at, scanner, beacon_mac, rssi, uptime_ms)
            SELECT ?, ?, ?, ?, ? FROM calibration_session WHERE recording_until>?
        """, (received_at, beacon["name"], beacon["beacon_mac"], beacon["rssi"], beacon["uptime_ms"], received_at))


def _movements(since: str) -> list[list[dict[str, str]]]:
    """The pushed buttons, split where the car turned or paused. The button where it turned belongs to both parts."""
    with connect_db() as db:
        marks = [dict(row) for row in db.execute(
            "SELECT pressed_at, position FROM calibration_marks WHERE pressed_at>=? ORDER BY pressed_at", (since,))]
    movements: list[list[dict[str, str]]] = []
    for mark in marks:
        last = movements[-1][-1] if movements else None
        if (last is None
                or datetime.fromisoformat(mark["pressed_at"]) - datetime.fromisoformat(last["pressed_at"]) > MAX_PAUSE):
            movements.append([])
        elif _distance(movements[-1]) * _distance([last, mark]) < 0:
            movements.append([last])
        movements[-1].append(mark)
    return movements


def _distance(movement: list[dict[str, str]]) -> int:
    """How many buttons further from the garage a movement ends than it began."""
    return POSITIONS.index(movement[-1]["position"]) - POSITIONS.index(movement[0]["position"])


def calibration_trips(since: str = "") -> list[dict[str, str]]:
    """The recorded trips past both scanners, oldest first. The direction follows from the order of the buttons."""
    trips = []
    for movement in _movements(since):
        ends = sorted(POSITIONS.index(movement[index]["position"]) for index in (0, -1))
        if ends[0] <= POSITIONS.index("D") and ends[1] >= POSITIONS.index("B"):
            trips.append({"direction": "leaving" if _distance(movement) > 0 else "returning",
                          "started_at": movement[0]["pressed_at"], "ended_at": movement[-1]["pressed_at"]})
    return trips


def calibration_state() -> dict[str, Any]:
    """What the page shows."""
    with received_beacons_lock:
        latest = list(received_beacons)[:LATEST_BEACONS]
    with connect_db() as db:
        session = db.execute("SELECT started_at, recording_until FROM calibration_session").fetchone()
        count = db.execute("SELECT COUNT(*) FROM calibration_beacons WHERE received_at>=?", (session["started_at"],)).fetchone()[0]
        tags = {row["mac_address"]: row for row in db.execute("SELECT mac_address, type, name FROM beacons")}
    movements = _movements(session["started_at"])
    directions = [trip["direction"] for trip in calibration_trips(session["started_at"])]
    beacons = []
    for beacon in latest:
        tag = tags.get(beacon["beacon_mac"])
        beacons.append({"received_at": beacon["received_at"], "scanner": beacon["name"], "rssi": beacon["rssi"],
                        "beacon_mac": beacon["beacon_mac"], "type": tag["type"] if tag else "", "name": tag["name"] if tag else ""})
    return {"recording": session["recording_until"] > _timestamp(), "pressed": [mark["position"] for mark in movements[-1]] if movements else [],
            "leaving_count": directions.count("leaving"), "returning_count": directions.count("returning"),
            "beacon_count": count, "latest_beacons": beacons}


def change_recording(change: CalibrationRecording) -> None:
    with connect_db() as db:
        if change.recording:
            db.execute("UPDATE calibration_session SET started_at=?, recording_until=?",
                       (_timestamp(change.age_ms), _timestamp(change.age_ms, MAX_RECORDING)))
        else:
            db.execute("UPDATE calibration_session SET recording_until=?", (_timestamp(change.age_ms),))
    logger.info("%s recording beacons for calibration", "Started" if change.recording else "Stopped")


def record_mark(mark: CalibrationMark) -> None:
    """Store a pushed button. The page repeats a request without an answer, so a known id is ignored."""
    with connect_db() as db:
        db.execute("INSERT OR IGNORE INTO calibration_marks(id, pressed_at, position) VALUES (?, ?, ?)",
                   (mark.id, _timestamp(mark.age_ms), mark.position))
