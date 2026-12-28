"""HTTP endpoints for managing nodes of any type."""

import logging
from typing import Any, Literal

from fastapi import APIRouter, HTTPException

from driveway.node_service import force_adopt, list_nodes, pulse_node, remove_node, update_node
from driveway.schemas import NodeAddress, NodeSettings
from driveway.state import saving_node

logger = logging.getLogger("driveway.api")
router = APIRouter(prefix="/api/nodes", tags=["nodes"])


@router.get("")
def get_nodes() -> list[dict[str, Any]]:
    return list_nodes()


@router.delete("/{node_type}/{name}")
def delete_node(node_type: str, name: str) -> dict[str, bool]:
    if not remove_node(node_type, name):
        raise HTTPException(status_code=404, detail="Node not found")
    logger.info("Removed %s node %s", node_type, name)
    return {"ok": True}


@router.patch("/{node_type}/{name}")
async def patch_node(node_type: str, name: str, settings: NodeSettings) -> dict[str, Any]:
    with saving_node(node_type, name):
        try:
            return await update_node(node_type, name, settings)
        except HTTPException as exc:
            logger.warning("Settings of %s node %s not changed: %s", node_type, name, exc.detail)
            raise


@router.post("/{node_type}/adopt")
async def force_adopt_node(node_type: str, address: NodeAddress) -> dict[str, Any]:
    """Adopt the node at this address, also if it is not announcing itself."""
    try:
        return await force_adopt(node_type, str(address.ip_address), address.api_port)
    except HTTPException as exc:
        logger.warning("No %s node adopted at %s: %s", node_type, address.ip_address, exc.detail)
        raise


@router.post("/{node_type}/{name}/{output}/pulse")
async def pulse_output(node_type: str, name: str, output: Literal["port", "light"]) -> dict[str, bool]:
    try:
        await pulse_node(node_type, name, output)
    except HTTPException as exc:
        logger.warning("No pulse sent to the %s of %s node %s: %s", output, node_type, name, exc.detail)
        raise
    return {"ok": True}
