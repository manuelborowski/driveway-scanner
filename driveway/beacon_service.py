"""Beacon filter helpers and synchronization with adopted nodes."""

from typing import Any

from fastapi import HTTPException

from driveway.config import MAC_PATTERN
from driveway.database import connect_db
from driveway.node_service import send_node_settings


def normalize_mac(mac: str) -> str:
    value = mac.strip().upper()
    if not MAC_PATTERN.fullmatch(value):
        raise HTTPException(status_code=422, detail="MAC address must be AABBCCDDEEFF or AA:BB:CC:DD:EE:FF")
    if ":" not in value:
        value = ":".join(value[index:index + 2] for index in range(0, 12, 2))
    return value


def all_beacons() -> list[dict[str, Any]]:
    with connect_db() as db:
        return [dict(row) for row in db.execute("SELECT mac_address, min_rssi FROM beacons ORDER BY mac_address")]


async def sync_beacon_filters() -> None:
    with connect_db() as db:
        filters = [dict(row) for row in db.execute("SELECT mac_address, min_rssi FROM beacons ORDER BY mac_address")]
        nodes = db.execute("SELECT * FROM nodes WHERE adopted=1").fetchall()
    for node in nodes:
        await send_node_settings(node, {}, filters)


async def save_beacon(mac_address: str, min_rssi: int) -> dict[str, Any]:
    mac = normalize_mac(mac_address)
    with connect_db() as db:
        db.execute("INSERT INTO beacons(mac_address, min_rssi) VALUES (?, ?) ON CONFLICT(mac_address) DO UPDATE SET min_rssi=excluded.min_rssi",
                   (mac, min_rssi))
        db.commit()
    await sync_beacon_filters()
    return {"mac_address": mac, "min_rssi": min_rssi}


async def remove_beacon(mac_address: str) -> None:
    mac = normalize_mac(mac_address)
    with connect_db() as db:
        if not db.execute("DELETE FROM beacons WHERE mac_address=?", (mac,)).rowcount:
            raise HTTPException(status_code=404, detail="Beacon not found")
        db.commit()
    await sync_beacon_filters()
