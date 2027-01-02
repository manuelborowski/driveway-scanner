"""SQLite connection and schema setup."""

import sqlite3

from driveway.config import DB_PATH


def connect_db() -> sqlite3.Connection:
    db = sqlite3.connect(DB_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def _has_column(db: sqlite3.Connection, table: str, column: str) -> bool:
    return db.execute("SELECT 1 FROM pragma_table_info(?) WHERE name=?", (table, column)).fetchone() is not None


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect_db() as db:
        # Change everything or, after an error, nothing.
        db.execute("BEGIN IMMEDIATE")
        # Before version 0.16, these tables had a run and a direction, which follow from the pushed buttons.
        # SQLite before 3.35 cannot drop a column, so the other columns are copied to a new table below.
        old_tables = [table for table in ("calibration_beacons", "calibration_marks") if _has_column(db, table, "run")]
        for table in old_tables:
            db.execute(f"ALTER TABLE {table} RENAME TO old_{table}")
        if _has_column(db, "calibration_session", "run"):
            db.execute("DROP TABLE calibration_session")
        db.execute("""
            CREATE TABLE IF NOT EXISTS beacons (
                mac_address TEXT PRIMARY KEY,
                type TEXT NOT NULL DEFAULT '',
                name TEXT NOT NULL DEFAULT '',
                min_rssi INTEGER NOT NULL CHECK(min_rssi BETWEEN -127 AND 0),
                enabled INTEGER NOT NULL DEFAULT 1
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
        # One row: when recording on the calibrate page started and ends.
        db.execute("""
            CREATE TABLE IF NOT EXISTS calibration_session (
                id INTEGER PRIMARY KEY CHECK(id = 1),
                started_at TEXT NOT NULL DEFAULT '',
                recording_until TEXT NOT NULL DEFAULT ''
            )
        """)
        db.execute("INSERT OR IGNORE INTO calibration_session(id) VALUES (1)")
        db.execute("""
            CREATE TABLE IF NOT EXISTS calibration_beacons (
                id INTEGER PRIMARY KEY,
                received_at TEXT NOT NULL,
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
                position TEXT NOT NULL
            )
        """)
        # Columns added in version 0.13.
        for table, column in (("beacons", "type"), ("beacons", "name"), ("calibration_session", "recording_until")):
            if not _has_column(db, table, column):
                db.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
        # Column added in version 0.18.
        if not _has_column(db, "beacons", "enabled"):
            db.execute("ALTER TABLE beacons ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1")
        for table in old_tables:
            columns = ", ".join(row["name"] for row in db.execute("SELECT name FROM pragma_table_info(?)", (table,)))
            db.execute(f"INSERT INTO {table}({columns}) SELECT {columns} FROM old_{table}")
            db.execute(f"DROP TABLE old_{table}")
        # One row: whether the events below operate the garage.
        db.execute("""
            CREATE TABLE IF NOT EXISTS garage_control (
                id INTEGER PRIMARY KEY CHECK(id = 1),
                enabled INTEGER NOT NULL DEFAULT 0
            )
        """)
        db.execute("INSERT OR IGNORE INTO garage_control(id) VALUES (1)")
        # The latest event of a tag tells whether it is at home. Only leaving has the peaks and the number of beacons.
        db.execute("""
            CREATE TABLE IF NOT EXISTS tag_events (
                id INTEGER PRIMARY KEY,
                occurred_at TEXT NOT NULL,
                beacon_mac TEXT NOT NULL,
                event TEXT NOT NULL,
                peak_1 INTEGER,
                peak_2 INTEGER,
                beacon_count INTEGER,
                result TEXT NOT NULL DEFAULT ''
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS trip_beacons (
                id INTEGER PRIMARY KEY,
                received_at TEXT NOT NULL,
                scanner INTEGER NOT NULL,
                beacon_mac TEXT NOT NULL,
                rssi INTEGER NOT NULL
            )
        """)
