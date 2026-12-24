"""Beacon filter helpers and synchronization with adopted nodes."""

from typing import Any

from fastapi import HTTPException

from driveway.config import MAC_PATTERN
from driveway.database import connect_db
from driveway.node_service import all_beacons, send_node_settings
from driveway.state import node_beacons, node_heartbeats_lock


def normalize_mac(mac: str) -> str:
    value = mac.strip().upper()
    if not MAC_PATTERN.fullmatch(value):
        raise HTTPException(status_code=422, detail="MAC address must be AABBCCDDEEFF or AA:BB:CC:DD:EE:FF")
    if ":" not in value:
        value = ":".join(value[index:index + 2] for index in range(0, 12, 2))
    return value


async def sync_beacon_filters() -> None:
    filters = all_beacons()
    with connect_db() as db:
        nodes = db.execute("SELECT * FROM nodes WHERE adopted=1").fetchall()
    errors = []
    for node in nodes:
        try:
            await send_node_settings(node, {}, filters)
        except HTTPException as exc:
            errors.append(exc.detail)
            continue
        with node_heartbeats_lock:
            node_beacons[node["scanner_id"]] = filters
    if errors:
        raise HTTPException(status_code=502, detail=f"{'; '.join(errors)}. The change is saved here and will be sent again "
                                                    "at the node's next heartbeat.")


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
