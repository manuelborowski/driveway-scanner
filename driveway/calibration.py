"""Calibration runs: received beacons and the car's position as marked on the calibrate page."""

import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from driveway.database import connect_db
from driveway.schemas import CalibrationMark, CalibrationSession
from driveway.state import received_beacons, received_beacons_lock

logger = logging.getLogger("driveway.calibration")

# Recording goes on this long after the last request from the page, because the phone can lock its screen
# or lose the Wi-Fi during a run.
RECORD_SECONDS = 30 * 60
LATEST_BEACONS = 20

_record_until = 0.0


def _timestamp(age_ms: int = 0) -> str:
    """The UTC time of something that happened this long ago. The fixed format can be compared as text."""
    return (datetime.now(timezone.utc) - timedelta(milliseconds=age_ms)).isoformat(timespec="milliseconds")


def record_calibration_beacon(beacon: dict[str, Any]) -> None:
    """Store a received beacon with the current run, if the calibrate page is in use."""
    if time.monotonic() >= _record_until:
        return
    with connect_db() as db:
        db.execute("""
            INSERT INTO calibration_beacons(received_at, tag, run, direction, scanner, beacon_mac, rssi, uptime_ms)
            SELECT ?, tag, run, direction, ?, ?, ?, ? FROM calibration_session
        """, (_timestamp(), beacon["name"], beacon["beacon_mac"], beacon["rssi"], beacon["uptime_ms"]))


def poll_calibration() -> dict[str, Any]:
    """Keep recording, and return what the page shows."""
    global _record_until
    if time.monotonic() >= _record_until:
        logger.info("Started recording beacons for calibration")
    _record_until = time.monotonic() + RECORD_SECONDS
    with connect_db() as db:
        session = db.execute("SELECT tag, run, direction, started_at FROM calibration_session").fetchone()
        run = (session["tag"], session["run"], session["direction"])
        marks = db.execute("SELECT DISTINCT position FROM calibration_marks WHERE tag=? AND run=? AND direction=? AND pressed_at>=?",
                           (*run, session["started_at"])).fetchall()
        count = db.execute("SELECT COUNT(*) FROM calibration_beacons WHERE tag=? AND run=? AND direction=?", run).fetchone()[0]
    with received_beacons_lock:
        latest = list(received_beacons)[:LATEST_BEACONS]
    return {"tag": session["tag"], "run": session["run"], "direction": session["direction"],
            "pressed": [mark["position"] for mark in marks], "beacon_count": count, "latest_beacons": latest}


def change_session(session: CalibrationSession) -> None:
    """Change the current tag, run and direction, also of the beacons received since the change was made on the page."""
    started_at = _timestamp(session.age_ms)
    run = (session.tag, session.run, session.direction)
    with connect_db() as db:
        db.execute("UPDATE calibration_session SET tag=?, run=?, direction=?, started_at=?", (*run, started_at))
        db.execute("UPDATE calibration_beacons SET tag=?, run=?, direction=? WHERE received_at>=?", (*run, started_at))
    logger.info("Calibration of %s: run %s, %s", *run)


def record_mark(mark: CalibrationMark) -> None:
    """Store a pushed button. The page repeats a request without an answer, so a known id is ignored."""
    with connect_db() as db:
        db.execute("INSERT OR IGNORE INTO calibration_marks(id, pressed_at, tag, run, direction, position) VALUES (?, ?, ?, ?, ?, ?)",
                   (mark.id, _timestamp(mark.age_ms), mark.tag, mark.run, mark.direction, mark.position))
