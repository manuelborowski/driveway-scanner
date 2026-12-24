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
        db.executescript("""
            CREATE TABLE IF NOT EXISTS nodes (
                scanner_id TEXT PRIMARY KEY,
                ip_address TEXT NOT NULL,
                api_port INTEGER NOT NULL DEFAULT 80,
                beacon_callback_url TEXT NOT NULL DEFAULT '',
                heartbeat_callback_url TEXT NOT NULL DEFAULT '',
                adopted INTEGER NOT NULL DEFAULT 0,
                last_seen TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS garage_nodes (
                hostname TEXT PRIMARY KEY,
                ip_address TEXT NOT NULL,
                port_callback_url TEXT NOT NULL DEFAULT '',
                light_callback_url TEXT NOT NULL DEFAULT '',
                heartbeat_callback_url TEXT NOT NULL DEFAULT '',
                logging_callback_url TEXT NOT NULL DEFAULT '',
                adopted INTEGER NOT NULL DEFAULT 0,
                last_seen TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS beacons (
                mac_address TEXT PRIMARY KEY,
                min_rssi INTEGER NOT NULL CHECK(min_rssi BETWEEN -127 AND 0)
            );
        """)
        node_columns = {row["name"] for row in db.execute("PRAGMA table_info(nodes)")}
        if "beacon_callback_url" not in node_columns:
            db.execute("ALTER TABLE nodes ADD COLUMN beacon_callback_url TEXT NOT NULL DEFAULT ''")
        if "heartbeat_callback_url" not in node_columns:
            db.execute("ALTER TABLE nodes ADD COLUMN heartbeat_callback_url TEXT NOT NULL DEFAULT ''")
