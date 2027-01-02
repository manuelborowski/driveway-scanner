"""Beacon filter helpers and synchronization with adopted nodes."""

import logging
from typing import Any

from fastapi import HTTPException

from driveway.config import MAC_PATTERN
from driveway.database import connect_db
from driveway.node_client import change_settings
from driveway.node_service import adopted_nodes, beacon_filters
from driveway.schemas import Beacon
from driveway.state import node_state_lock, node_synced

logger = logging.getLogger("driveway.beacons")


def normalize_mac(mac: str) -> str:
    value = mac.strip().upper()
    if not MAC_PATTERN.fullmatch(value):
        raise HTTPException(status_code=422, detail="MAC address must be AABBCCDDEEFF or AA:BB:CC:DD:EE:FF")
    if ":" not in value:
        value = ":".join(value[index:index + 2] for index in range(0, 12, 2))
    return value


def all_beacons() -> list[dict[str, Any]]:
    with connect_db() as db:
        rows = db.execute("SELECT mac_address, type, name, min_rssi, enabled FROM beacons ORDER BY mac_address")
        return [{**dict(row), "enabled": bool(row["enabled"])} for row in rows]


def beacon_disabled(mac: str) -> bool:
    with connect_db() as db:
        return db.execute("SELECT 1 FROM beacons WHERE mac_address=? AND NOT enabled", (mac,)).fetchone() is not None


async def sync_beacon_filters() -> None:
    filters = beacon_filters()
    errors = []
    for node in adopted_nodes():
        # Only nodes that report beacons have filters.
        if "beacon" not in node["callbacks"]:
            continue
        try:
            await change_settings(node, {"beacon_filters": filters})
        except HTTPException as exc:
            logger.warning("%s", exc.detail)
            errors.append(exc.detail)
            continue
        with node_state_lock:
            node_synced[node["node_type"], node["name"]] = filters
    if errors:
        raise HTTPException(status_code=502, detail=f"{'; '.join(errors)}. The change is saved here and will be sent again "
                                                    "at the node's next heartbeat.")


async def save_beacon(beacon: Beacon) -> dict[str, Any]:
    mac = normalize_mac(beacon.mac_address)
    before = beacon_filters()
    with connect_db() as db:
        db.execute("""
            INSERT INTO beacons(mac_address, type, name, min_rssi, enabled) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(mac_address) DO UPDATE SET type=excluded.type, name=excluded.name, min_rssi=excluded.min_rssi,
                enabled=excluded.enabled
        """, (mac, beacon.type, beacon.name, beacon.min_rssi, beacon.enabled))
        db.commit()
    logger.info("Saved beacon %s: %s %s, minimum RSSI %s, %s", mac, beacon.type, beacon.name, beacon.min_rssi,
                "enabled" if beacon.enabled else "disabled")
    # The nodes do not use the type and name.
    if beacon_filters() != before:
        await sync_beacon_filters()
    return {**beacon.model_dump(), "mac_address": mac}


async def remove_beacon(mac_address: str) -> None:
    mac = normalize_mac(mac_address)
    with connect_db() as db:
        if not db.execute("DELETE FROM beacons WHERE mac_address=?", (mac,)).rowcount:
            raise HTTPException(status_code=404, detail="Beacon not found")
        db.commit()
    logger.info("Removed beacon %s", mac)
    await sync_beacon_filters()
