"""Leaving and returning of the BLE tags: follows each tag, and keeps the events and the beacons around them."""

import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Any

from driveway.config import BACK_SCANNER, FRONT_SCANNER
from driveway.database import connect_db
from driveway.detection import DEFAULT_PEAK, TagDetector

logger = logging.getLogger("driveway.presence")

# The levels follow the median peak of this many passes, within a limit, so that one odd pass changes nothing.
PASSES = 10
MAX_SHIFT = 10
# Warn if the last few passes were this much weaker than the calibration.
WEAK_PASSES = 3
WEAK_DB = 6
PASS_SECONDS = 30
# Beacons are kept while a tag is near the scanners and for a while after. A parked car sends over 100,000 a day.
NEAR = -20
TRIP_SECONDS = 120
KEEP_DAYS = 30
LATEST_EVENTS = 20


@dataclass
class TagEvent:
    id: int
    beacon_mac: str
    event: str
    tag: str


@dataclass
class _Tag:
    detector: TagDetector
    # Peak according to the calibration runs.
    calibrated: float
    store_until: float = float("-inf")


_tags: dict[str, _Tag] = {}
_tags_lock = threading.Lock()


def _timestamp(moment: datetime | None = None) -> str:
    return (moment or datetime.now(timezone.utc)).isoformat(timespec="milliseconds")


def tag_label(mac: str) -> str:
    with connect_db() as db:
        row = db.execute("SELECT type, name FROM beacons WHERE mac_address=?", (mac,)).fetchone()
    return f"{row['type']} {row['name']}".strip() or mac if row else mac


def _calibrated_peak(mac: str) -> float:
    """The median peak of the runs on the calibrate page, between the first and last button of each."""
    with connect_db() as db:
        rows = db.execute("""
            SELECT AVG(peak) FROM (
                SELECT b.run, b.direction, b.scanner, MAX(b.rssi) AS peak FROM calibration_beacons b
                JOIN (SELECT run, direction, MIN(pressed_at) AS first, MAX(pressed_at) AS last FROM calibration_marks
                      GROUP BY run, direction HAVING COUNT(DISTINCT position) > 4) r
                    ON r.run=b.run AND r.direction=b.direction AND b.received_at BETWEEN r.first AND r.last
                WHERE b.beacon_mac=? AND b.scanner IN (?, ?) GROUP BY b.run, b.direction, b.scanner
            ) GROUP BY run, direction HAVING COUNT(*)=2
        """, (mac, FRONT_SCANNER, BACK_SCANNER)).fetchall()
    return median(row[0] for row in rows) if rows else DEFAULT_PEAK


def _passes(mac: str) -> list[dict[str, Any]]:
    """The latest passes, newest first."""
    with connect_db() as db:
        return [dict(row) for row in db.execute("""
            SELECT (peak_1 + peak_2) / 2.0 AS peak, beacon_count FROM tag_events
            WHERE beacon_mac=? AND event='leaving' ORDER BY id DESC LIMIT ?
        """, (mac, PASSES))]


def _current_peak(calibrated: float, passes: list[dict[str, Any]]) -> float:
    # The calibration counts until there are enough passes.
    peak = median([item["peak"] for item in passes] + [calibrated] * (PASSES - len(passes)))
    return max(calibrated - MAX_SHIFT, min(calibrated + MAX_SHIFT, peak))


def _load_tag(mac: str) -> _Tag:
    with connect_db() as db:
        latest = db.execute("SELECT event FROM tag_events WHERE beacon_mac=? ORDER BY id DESC LIMIT 1", (mac,)).fetchone()
    calibrated = _calibrated_peak(mac)
    # A new tag counts as being at home. If it is not, that is right again after its first return.
    return _Tag(TagDetector(not latest or latest["event"] != "leaving", _current_peak(calibrated, _passes(mac))), calibrated)


def observe_tag(mac: str, scanner_name: str, rssi: int) -> TagEvent | None:
    """Follow a tag with a received beacon. Returns an event if the tag has just left or returned."""
    scanner = {FRONT_SCANNER: 1, BACK_SCANNER: 2}.get(scanner_name)
    if scanner is None:
        return None
    now = time.monotonic()
    with _tags_lock:
        if mac not in _tags:
            _tags[mac] = _load_tag(mac)
        tag = _tags[mac]
        event = tag.detector.add(scanner, rssi, now)
        _store_beacon(tag, mac, scanner, rssi, now)
        return _store_event(tag, mac, event, now) if event else None


def _store_beacon(tag: _Tag, mac: str, scanner: int, rssi: int, now: float) -> None:
    rows = [(now, scanner, rssi)]
    if rssi >= tag.detector.peak + NEAR:
        if now >= tag.store_until:
            # The approach was not stored yet.
            rows = list(tag.detector.history)
        tag.store_until = now + TRIP_SECONDS
    if now >= tag.store_until:
        return
    received_at = datetime.now(timezone.utc)
    with connect_db() as db:
        db.executemany("INSERT INTO trip_beacons(received_at, scanner, beacon_mac, rssi) VALUES (?, ?, ?, ?)",
                       [(_timestamp(received_at - timedelta(seconds=now - moment)), number, mac, value) for moment, number, value in rows])


def _store_event(tag: _Tag, mac: str, event: str, now: float) -> TagEvent:
    label = tag_label(mac)
    peak_1 = peak_2 = count = None
    if event == "leaving":
        peak_1, peak_2 = tag.detector.peaks()
        count = sum(moment > now - PASS_SECONDS for moment, _, _ in tag.detector.history)
        _check_signal(mac, label, count)
    with connect_db() as db:
        event_id = db.execute("INSERT INTO tag_events(occurred_at, beacon_mac, event, peak_1, peak_2, beacon_count) VALUES (?, ?, ?, ?, ?, ?)",
                              (_timestamp(), mac, event, peak_1, peak_2, count)).lastrowid
        db.execute("DELETE FROM trip_beacons WHERE received_at<?", (_timestamp(datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)),))
    if event == "leaving":
        logger.info("%s is leaving (strongest signal %s and %s dBm, %s beacons)", label, peak_1, peak_2, count)
        passes = _passes(mac)
        tag.detector.peak = _current_peak(tag.calibrated, passes)
        recent = [item["peak"] for item in passes[:WEAK_PASSES]]
        if len(recent) == WEAK_PASSES and median(recent) <= tag.calibrated - WEAK_DB:
            logger.warning("The signal of %s has become weak. Check its battery.", label)
    elif event == "returning":
        logger.info("%s is returning", label)
    else:
        logger.warning("%s is at home, but its return was not noticed in time", label)
    return TagEvent(event_id, mac, event, label)


def _check_signal(mac: str, label: str, count: int) -> None:
    earlier = [item["beacon_count"] for item in _passes(mac)]
    if len(earlier) >= WEAK_PASSES and count < median(earlier) / 2:
        logger.warning("Received only %s beacons of %s while it passed, usually %.0f", count, label, median(earlier))


def set_result(event: TagEvent, result: str) -> None:
    with connect_db() as db:
        db.execute("UPDATE tag_events SET result=? WHERE id=?", (result, event.id))


def garage_control_enabled() -> bool:
    with connect_db() as db:
        return bool(db.execute("SELECT enabled FROM garage_control").fetchone()["enabled"])


def enable_garage_control(enabled: bool) -> None:
    with connect_db() as db:
        db.execute("UPDATE garage_control SET enabled=?", (int(enabled),))
    logger.info("Automatic garage control %s", "on" if enabled else "off")


def presence_overview() -> dict[str, Any]:
    """The state of each tag and the latest events, for the configuration page."""
    with connect_db() as db:
        tags = [dict(row) for row in db.execute("""
            SELECT mac_address, type, name, (SELECT event FROM tag_events WHERE beacon_mac=mac_address ORDER BY id DESC LIMIT 1) AS event
            FROM beacons ORDER BY mac_address
        """)]
        events = [dict(row) for row in db.execute("""
            SELECT e.*, COALESCE(b.type, '') AS type, COALESCE(b.name, '') AS name
            FROM tag_events e LEFT JOIN beacons b ON b.mac_address=e.beacon_mac ORDER BY e.id DESC LIMIT ?
        """, (LATEST_EVENTS,))]
    return {"enabled": garage_control_enabled(), "tags": tags, "events": events}
