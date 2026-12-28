"""Calibration runs: received beacons and the car's position as marked on the calibrate page."""

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from driveway.database import connect_db
from driveway.schemas import CalibrationMark, CalibrationRecording, CalibrationSession
from driveway.state import received_beacons, received_beacons_lock

logger = logging.getLogger("driveway.calibration")

# Recording ends this long after the start, in case it is not stopped on the page.
MAX_RECORDING = timedelta(hours=2)
LATEST_BEACONS = 20


def _timestamp(age_ms: int = 0, add: timedelta = timedelta()) -> str:
    """The UTC time of something that happened this long ago. The fixed format can be compared as text."""
    return (datetime.now(timezone.utc) - timedelta(milliseconds=age_ms) + add).isoformat(timespec="milliseconds")


def record_calibration_beacon(beacon: dict[str, Any]) -> None:
    """Store a received beacon with the current run, while recording."""
    received_at = _timestamp()
    with connect_db() as db:
        db.execute("""
            INSERT INTO calibration_beacons(received_at, run, direction, scanner, beacon_mac, rssi, uptime_ms)
            SELECT ?, run, direction, ?, ?, ?, ? FROM calibration_session WHERE recording_until>?
        """, (received_at, beacon["name"], beacon["beacon_mac"], beacon["rssi"], beacon["uptime_ms"], received_at))


def calibration_state() -> dict[str, Any]:
    """What the page shows."""
    with received_beacons_lock:
        latest = list(received_beacons)[:LATEST_BEACONS]
    with connect_db() as db:
        session = db.execute("SELECT run, direction, started_at, recording_until FROM calibration_session").fetchone()
        run = (session["run"], session["direction"])
        marks = db.execute("SELECT DISTINCT position FROM calibration_marks WHERE run=? AND direction=? AND pressed_at>=?",
                           (*run, session["started_at"])).fetchall()
        count = db.execute("SELECT COUNT(*) FROM calibration_beacons WHERE run=? AND direction=?", run).fetchone()[0]
        tags = {row["mac_address"]: row for row in db.execute("SELECT mac_address, type, name FROM beacons")}
    beacons = []
    for beacon in latest:
        tag = tags.get(beacon["beacon_mac"])
        beacons.append({"received_at": beacon["received_at"], "scanner": beacon["name"], "rssi": beacon["rssi"],
                        "beacon_mac": beacon["beacon_mac"], "type": tag["type"] if tag else "", "name": tag["name"] if tag else ""})
    return {"run": session["run"], "direction": session["direction"], "recording": session["recording_until"] > _timestamp(),
            "pressed": [mark["position"] for mark in marks], "beacon_count": count, "latest_beacons": beacons}


def change_recording(change: CalibrationRecording) -> None:
    until = _timestamp(change.age_ms, MAX_RECORDING if change.recording else timedelta())
    with connect_db() as db:
        db.execute("UPDATE calibration_session SET recording_until=?", (until,))
    logger.info("%s recording beacons for calibration", "Started" if change.recording else "Stopped")


def change_session(session: CalibrationSession) -> None:
    """Change the current run and direction, also of the beacons received since the change was made on the page."""
    started_at = _timestamp(session.age_ms)
    run = (session.run, session.direction)
    with connect_db() as db:
        db.execute("UPDATE calibration_session SET run=?, direction=?, started_at=?", (*run, started_at))
        db.execute("UPDATE calibration_beacons SET run=?, direction=? WHERE received_at>=?", (*run, started_at))
    logger.info("Calibration run %s, %s", *run)


def record_mark(mark: CalibrationMark) -> None:
    """Store a pushed button. The page repeats a request without an answer, so a known id is ignored."""
    with connect_db() as db:
        db.execute("INSERT OR IGNORE INTO calibration_marks(id, pressed_at, run, direction, position) VALUES (?, ?, ?, ?, ?)",
                   (mark.id, _timestamp(mark.age_ms), mark.run, mark.direction, mark.position))
