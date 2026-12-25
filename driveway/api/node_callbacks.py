"""Node callback ingestion and received-observation endpoints."""

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request

from driveway.beacon_service import normalize_mac
from driveway.garage_service import record_status
from driveway.node_service import check_node_firmware, record_heartbeat, sync_node_beacons
from driveway.schemas import BeaconObservation, GarageStatus, Heartbeat
from driveway.state import received_beacons, received_beacons_lock

router = APIRouter(tags=["received beacons"])


@router.post("/api/v1/callbacks/beacon")
def receive_beacon(beacon: BeaconObservation) -> dict[str, bool]:
    record = {
        "scanner_id": beacon.scanner_id,
        "beacon_mac": normalize_mac(beacon.beacon_mac),
        "rssi": beacon.rssi,
        "uptime_ms": beacon.uptime_ms,
        "received_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    with received_beacons_lock:
        received_beacons.appendleft(record)
    return {"ok": True}


@router.post("/api/v1/callbacks/heartbeat")
def receive_heartbeat(heartbeat: Heartbeat, request: Request, background_tasks: BackgroundTasks) -> dict[str, bool]:
    record_heartbeat(heartbeat)
    # The node cannot answer requests until its heartbeat is acknowledged, so sync and read its version after the response.
    background_tasks.add_task(sync_node_beacons, heartbeat.scanner_id, request.client.host if request.client else None)
    # This comes second because the sync also finds the node's new IP address after a power-up.
    background_tasks.add_task(check_node_firmware, heartbeat.scanner_id)
    return {"ok": True}


@router.post("/api/v1/callbacks/garage")
def receive_garage_status(status: GarageStatus) -> dict[str, bool]:
    if not record_status(status):
        raise HTTPException(status_code=404, detail="Garage node not found")
    return {"ok": True}


@router.get("/api/received-beacons")
def get_received_beacons() -> list[dict[str, Any]]:
    with received_beacons_lock:
        return list(received_beacons)[:200]


