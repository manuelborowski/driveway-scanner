"""Removal of saved nodes that are back in orphan mode."""

import asyncio
import logging
import sqlite3
import threading

from fastapi import HTTPException

from driveway.node_client import is_node, read_settings
from driveway.node_service import get_node, remove_node
from driveway.state import node_saves, node_saves_lock, nodes_saving

logger = logging.getLogger("driveway.orphans")


def is_orphan(node_type: str, name: str, ip_address: str, api_port: int) -> bool | None:
    """Ask the device at this address for its mode. None if the node does not answer there."""
    device = {"node_type": node_type, "name": name, "ip_address": ip_address, "api_port": api_port}
    try:
        settings = asyncio.run(read_settings(device))
    except HTTPException:
        return None
    return settings.get("adopted") is False if is_node(settings, node_type, name) else None


def saved_address(node_type: str, name: str) -> tuple[str, int] | None:
    node = get_node(node_type, name)
    return (node["ip_address"], node["api_port"]) if node and node["adopted"] else None


def remove_orphan(node_type: str, name: str, ip_address: str, api_port: int) -> bool:
    """Remove a saved node that announced itself, once the node confirms that it is in orphan mode.

    An announcement alone is not enough: one sent just before adoption can be handled after it.
    """
    key = (node_type, name)
    with node_saves_lock:
        saves = node_saves[key]
    if not is_orphan(node_type, name, ip_address, api_port):
        return False
    address = saved_address(node_type, name)
    if address is None:
        return False
    # Two devices can have the same name, so the announcement may come from another device than the saved one.
    if address != (ip_address, api_port) and is_orphan(node_type, name, *address) is False:
        logger.warning("Ignored %s node %s at %s: the saved node with that name is at %s", node_type, name, ip_address, address[0])
        return False
    with node_saves_lock:
        if nodes_saving[key] or node_saves[key] != saves or saved_address(node_type, name) is None:
            return False
        removed = remove_node(node_type, name)
    if removed:
        logger.info("Removed saved %s node %s: it is in orphan mode", node_type, name)
    return removed


def _remove_orphan(node_type: str, name: str, ip_address: str, api_port: int) -> None:
    try:
        remove_orphan(node_type, name, ip_address, api_port)
    except sqlite3.Error as exc:
        # The next announcement tries again.
        logger.warning("Could not remove %s node %s: %s", node_type, name, exc)


def remove_orphan_in_background(node_type: str, name: str, ip_address: str, api_port: int) -> None:
    threading.Thread(target=_remove_orphan, args=(node_type, name, ip_address, api_port), daemon=True).start()
