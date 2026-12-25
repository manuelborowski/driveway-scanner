"""HTTP endpoints for managing garage nodes."""

from typing import Any

from fastapi import APIRouter, HTTPException

from driveway.garage_service import list_garage_nodes, remove_garage_node, update_garage_node
from driveway.schemas import GarageNodeSettings
from driveway.state import saving_node

router = APIRouter(prefix="/api/garage-nodes", tags=["garage nodes"])


@router.get("")
def get_garage_nodes() -> list[dict[str, Any]]:
    return list_garage_nodes()


@router.delete("/{hostname}")
def delete_garage_node(hostname: str) -> dict[str, bool]:
    if not remove_garage_node(hostname):
        raise HTTPException(status_code=404, detail="Garage node not found")
    return {"ok": True}


@router.patch("/{hostname}")
async def patch_garage_node(hostname: str, settings: GarageNodeSettings) -> dict[str, Any]:
    with saving_node("garage", hostname):
        return await update_garage_node(hostname, settings)
