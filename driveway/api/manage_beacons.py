"""HTTP endpoints for managing configured beacon filters."""

from typing import Any

from fastapi import APIRouter

from driveway.beacon_service import all_beacons, remove_beacon, save_beacon
from driveway.schemas import Beacon

router = APIRouter(prefix="/api/beacons", tags=["beacons"])


@router.get("")
def get_beacons() -> list[dict[str, Any]]:
    return all_beacons()


@router.post("")
async def upsert_beacon(beacon: Beacon) -> dict[str, Any]:
    return await save_beacon(beacon.mac_address, beacon.min_rssi)


@router.delete("/{mac_address}")
async def delete_beacon(mac_address: str) -> dict[str, bool]:
    await remove_beacon(mac_address)
    return {"ok": True}
