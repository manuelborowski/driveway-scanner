"""Removal of saved nodes that are back in orphan mode."""

import logging
import sqlite3
import threading

import httpx

from driveway.database import connect_db
from driveway.garage_service import API_PORT, remove_garage_node
from driveway.node_service import remove_node
from driveway.state import node_saves, node_saves_lock, nodes_saving

logger = logging.getLogger("driveway.orphans")


def is_orphan(node_type: str, name: str, ip_address: str, api_port: int) -> bool | None:
    """Ask the device at this address for its mode. None if the node does not answer there."""
    path = "/api/v1/settings" if node_type == "scanner" else "/api/v1/status"
    try:
        response = httpx.get(f"http://{ip_address}:{api_port}{path}", timeout=4)
        response.raise_for_status()
        state = response.json()
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        return None
    if not isinstance(state, dict) or state.get("scanner_id" if node_type == "scanner" else "hostname") != name:
        return None
    return state.get("adopted") is False if node_type == "scanner" else state.get("mode") == "orphan"


def saved_address(node_type: str, name: str) -> tuple[str, int] | None:
    with connect_db() as db:
        if node_type == "scanner":
            row = db.execute("SELECT ip_address, api_port FROM nodes WHERE scanner_id=? AND adopted=1", (name,)).fetchone()
            return (row["ip_address"], row["api_port"]) if row else None
        row = db.execute("SELECT ip_address FROM garage_nodes WHERE hostname=? AND adopted=1", (name,)).fetchone()
        return (row["ip_address"], API_PORT) if row else None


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
    # Every new scanner has the same ID, so the announcement may come from another device than the saved one.
    if address != (ip_address, api_port) and is_orphan(node_type, name, *address) is False:
        logger.warning("Ignored %s node %s at %s: the saved node with that name is at %s", node_type, name, ip_address, address[0])
        return False
    with node_saves_lock:
        if nodes_saving[key] or node_saves[key] != saves or saved_address(node_type, name) is None:
            return False
        removed = remove_node(name) if node_type == "scanner" else remove_garage_node(name)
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
