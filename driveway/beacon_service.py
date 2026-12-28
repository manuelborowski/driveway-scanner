"""Beacon filter helpers and synchronization with adopted nodes."""

import logging
from typing import Any

from fastapi import HTTPException

from driveway.config import MAC_PATTERN
from driveway.database import connect_db
from driveway.node_client import change_settings
from driveway.node_service import adopted_nodes, all_beacons
from driveway.state import node_state_lock, node_synced

logger = logging.getLogger("driveway.beacons")


def normalize_mac(mac: str) -> str:
    value = mac.strip().upper()
    if not MAC_PATTERN.fullmatch(value):
        raise HTTPException(status_code=422, detail="MAC address must be AABBCCDDEEFF or AA:BB:CC:DD:EE:FF")
    if ":" not in value:
        value = ":".join(value[index:index + 2] for index in range(0, 12, 2))
    return value


async def sync_beacon_filters() -> None:
    filters = all_beacons()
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


async def save_beacon(mac_address: str, min_rssi: int) -> dict[str, Any]:
    mac = normalize_mac(mac_address)
    with connect_db() as db:
        db.execute("INSERT INTO beacons(mac_address, min_rssi) VALUES (?, ?) ON CONFLICT(mac_address) DO UPDATE SET min_rssi=excluded.min_rssi",
                   (mac, min_rssi))
        db.commit()
    logger.info("Saved beacon %s with minimum RSSI %s", mac, min_rssi)
    await sync_beacon_filters()
    return {"mac_address": mac, "min_rssi": min_rssi}


async def remove_beacon(mac_address: str) -> None:
    mac = normalize_mac(mac_address)
    with connect_db() as db:
        if not db.execute("DELETE FROM beacons WHERE mac_address=?", (mac,)).rowcount:
            raise HTTPException(status_code=404, detail="Beacon not found")
        db.commit()
    logger.info("Removed beacon %s", mac)
    await sync_beacon_filters()
