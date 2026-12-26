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
