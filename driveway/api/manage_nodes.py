"""HTTP endpoints for managing nodes of any type."""

from typing import Any, Literal

from fastapi import APIRouter, HTTPException

from driveway.node_service import list_nodes, pulse_node, remove_node, update_node
from driveway.schemas import NodeSettings
from driveway.state import saving_node

router = APIRouter(prefix="/api/nodes", tags=["nodes"])


@router.get("")
def get_nodes() -> list[dict[str, Any]]:
    return list_nodes()


@router.delete("/{node_type}/{name}")
def delete_node(node_type: str, name: str) -> dict[str, bool]:
    if not remove_node(node_type, name):
        raise HTTPException(status_code=404, detail="Node not found")
    return {"ok": True}


@router.patch("/{node_type}/{name}")
async def patch_node(node_type: str, name: str, settings: NodeSettings) -> dict[str, Any]:
    with saving_node(node_type, name):
        return await update_node(node_type, name, settings)


@router.post("/{node_type}/{name}/{output}/pulse")
async def pulse_output(node_type: str, name: str, output: Literal["port", "light"]) -> dict[str, bool]:
    await pulse_node(node_type, name, output)
    return {"ok": True}
