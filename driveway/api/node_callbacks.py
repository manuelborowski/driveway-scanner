"""Beacon callback ingestion and received-observation endpoints."""

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter

from driveway.beacon_service import normalize_mac
from driveway.schemas import BeaconObservation, Heartbeat
from driveway.state import node_heartbeats, node_heartbeats_lock, received_beacons, received_beacons_lock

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
def receive_heartbeat(heartbeat: Heartbeat) -> dict[str, bool]:
    with node_heartbeats_lock:
        node_heartbeats[heartbeat.scanner_id] = datetime.now(timezone.utc)
    return {"ok": True}


@router.get("/api/received-beacons")
def get_received_beacons() -> list[dict[str, Any]]:
    with received_beacons_lock:
        return list(received_beacons)[:200]


