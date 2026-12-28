"""Node callback ingestion and received-observation endpoints."""

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Body, HTTPException
from pydantic import ValidationError

from driveway.beacon_service import normalize_mac
from driveway.calibration import record_calibration_beacon
from driveway.node_service import record_log, record_status, sync_node
from driveway.schemas import BeaconObservation, NodeLog, NodeStatus
from driveway.state import received_beacons, received_beacons_lock

router = APIRouter(tags=["node callbacks"])


@router.post("/api/v1/callbacks")
def receive_callback(background_tasks: BackgroundTasks, message: dict[str, Any] = Body()) -> dict[str, bool]:
    """Receive a callback of any topic from any node type. The body says what it is."""
    try:
        if message.get("topic") == "beacon":
            record_beacon(BeaconObservation.model_validate(message))
            return {"ok": True}
        if message.get("topic") == "logging":
            if not record_log(NodeLog.model_validate(message)):
                raise HTTPException(status_code=404, detail="Node not found")
            return {"ok": True}
        status = NodeStatus.model_validate(message)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_url=False, include_input=False, include_context=False)) from exc
    if not record_status(status):
        raise HTTPException(status_code=404, detail="Node not found")
    if status.topic == "heartbeat":
        # A scanner cannot answer requests until its heartbeat is acknowledged, so sync after the response.
        background_tasks.add_task(sync_node, status.node, status.name)
    return {"ok": True}


def record_beacon(beacon: BeaconObservation) -> None:
    record = {
        "name": beacon.name,
        "beacon_mac": normalize_mac(beacon.beacon_mac),
        "rssi": beacon.rssi,
        "uptime_ms": beacon.uptime_ms,
        "received_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    with received_beacons_lock:
        received_beacons.appendleft(record)
    record_calibration_beacon(record)


@router.get("/api/received-beacons")
def get_received_beacons() -> list[dict[str, Any]]:
    with received_beacons_lock:
        return list(received_beacons)[:200]
