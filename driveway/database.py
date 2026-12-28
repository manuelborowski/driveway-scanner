"""SQLite connection and schema setup."""

import sqlite3

from driveway.config import DB_PATH


def connect_db() -> sqlite3.Connection:
    db = sqlite3.connect(DB_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect_db() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS beacons (
                mac_address TEXT PRIMARY KEY,
                min_rssi INTEGER NOT NULL CHECK(min_rssi BETWEEN -127 AND 0)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS devices (
                node_type TEXT NOT NULL,
                name TEXT NOT NULL,
                ip_address TEXT NOT NULL,
                api_port INTEGER NOT NULL,
                callbacks TEXT NOT NULL DEFAULT '{}',
                adopted INTEGER NOT NULL DEFAULT 0,
                last_seen TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (node_type, name)
            )
        """)
        # One row: the BLE tag, run and direction selected on the calibrate page.
        db.execute("""
            CREATE TABLE IF NOT EXISTS calibration_session (
                id INTEGER PRIMARY KEY CHECK(id = 1),
                tag TEXT NOT NULL DEFAULT 'Eye Beacon',
                run INTEGER NOT NULL DEFAULT 1,
                direction TEXT NOT NULL DEFAULT 'leaving',
                started_at TEXT NOT NULL DEFAULT ''
            )
        """)
        db.execute("INSERT OR IGNORE INTO calibration_session(id) VALUES (1)")
        db.execute("""
            CREATE TABLE IF NOT EXISTS calibration_beacons (
                id INTEGER PRIMARY KEY,
                received_at TEXT NOT NULL,
                tag TEXT NOT NULL DEFAULT '',
                run INTEGER NOT NULL,
                direction TEXT NOT NULL,
                scanner TEXT NOT NULL,
                beacon_mac TEXT NOT NULL,
                rssi INTEGER NOT NULL,
                uptime_ms INTEGER NOT NULL
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS calibration_marks (
                id TEXT PRIMARY KEY,
                pressed_at TEXT NOT NULL,
                tag TEXT NOT NULL DEFAULT '',
                run INTEGER NOT NULL,
                direction TEXT NOT NULL,
                position TEXT NOT NULL
            )
        """)
        # The first tables had no tag. Runs recorded in those keep an empty one.
        for table, default in (("session", "Eye Beacon"), ("beacons", ""), ("marks", "")):
            if not db.execute("SELECT 1 FROM pragma_table_info(?) WHERE name='tag'", (f"calibration_{table}",)).fetchone():
                db.execute(f"ALTER TABLE calibration_{table} ADD COLUMN tag TEXT NOT NULL DEFAULT '{default}'")
