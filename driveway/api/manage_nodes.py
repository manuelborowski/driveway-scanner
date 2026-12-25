"""HTTP endpoints for managing scanner nodes."""

from typing import Any

from fastapi import APIRouter, HTTPException

from driveway.node_service import list_nodes, remove_node, update_node
from driveway.schemas import NodeSettings
from driveway.state import saving_node

router = APIRouter(prefix="/api/nodes", tags=["nodes"])


@router.get("")
def get_nodes() -> list[dict[str, Any]]:
    return list_nodes()


@router.delete("/{scanner_id}")
def delete_node(scanner_id: str) -> dict[str, bool]:
    if not remove_node(scanner_id):
        raise HTTPException(status_code=404, detail="Node not found")
    return {"ok": True}


@router.patch("/{scanner_id}")
async def patch_node(scanner_id: str, settings: NodeSettings) -> dict[str, Any]:
    with saving_node("scanner", scanner_id):
        return await update_node(scanner_id, settings)
