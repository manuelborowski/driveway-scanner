"""Storage, settings and reported status of nodes. Nothing here depends on the node type, except the heartbeat times."""

import json
import logging
import socket
import sqlite3
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException

from driveway.config import CALLBACK_BASE_URL, WEB_PORT, heartbeat_interval, heartbeat_timeout
from driveway.database import connect_db
from driveway.node_client import Node, change_settings, is_node, pulse, read_settings
from driveway.schemas import Announcement, NodeIdentity, NodeLog, NodeSettings, NodeStatus
from driveway.state import node_firmware, node_state_lock, node_statuses, node_sync_errors, node_synced, saving_node

logger = logging.getLogger("driveway.nodes")

_NODE_STATE = (node_statuses, node_firmware, node_synced, node_sync_errors)


def beacon_filters() -> list[dict[str, Any]]:
    """The filters as the nodes know them: only of enabled beacons, without the type and name."""
    with connect_db() as db:
        return [dict(row) for row in db.execute("SELECT mac_address, min_rssi FROM beacons WHERE enabled ORDER BY mac_address")]


def get_node(node_type: str, name: str) -> dict[str, Any] | None:
    with connect_db() as db:
        row = db.execute("SELECT * FROM devices WHERE node_type=? AND name=?", (node_type, name)).fetchone()
    return _node(row) if row else None


def _node(row: sqlite3.Row) -> dict[str, Any]:
    return {**dict(row), "callbacks": json.loads(row["callbacks"])}


def adopted_nodes() -> list[dict[str, Any]]:
    with connect_db() as db:
        return [_node(row) for row in db.execute("SELECT * FROM devices WHERE adopted=1")]


def record_announcement(announcement: Announcement) -> None:
    with connect_db() as db:
        db.execute("""
            INSERT INTO devices(node_type, name, ip_address, api_port) VALUES (?, ?, ?, ?)
            ON CONFLICT(node_type, name) DO UPDATE SET ip_address=excluded.ip_address,
                api_port=excluded.api_port, last_seen=CURRENT_TIMESTAMP
        """, (announcement.node, announcement.name, str(announcement.ip_address), announcement.api_port))
    with node_state_lock:
        node_firmware[announcement.node, announcement.name] = announcement.firmware_version


def record_status(status: NodeStatus) -> bool:
    """Keep the latest status of a known node and follow it to a new IP address."""
    key = (status.node, status.name)
    with connect_db() as db:
        known = db.execute("""
            UPDATE devices SET ip_address=?, api_port=?, last_seen=CURRENT_TIMESTAMP WHERE node_type=? AND name=?
        """, (str(status.ip_address), status.api_port, *key)).rowcount > 0
    if not known:
        return False
    now = datetime.now(timezone.utc)
    with node_state_lock:
        node_firmware[key] = status.firmware_version
        if key in node_statuses:
            received_at, previous = node_statuses[key]
            if status.topic == "heartbeat":
                # The second check catches a node that was off for longer than its earlier uptime.
                if status.uptime_seconds < previous.uptime_seconds or status.uptime_seconds < (now - received_at).total_seconds():
                    node_synced.pop(key, None)
            elif previous.uptime_seconds >= status.uptime_seconds and hasattr(previous, "mode"):
                # A garage node sends each topic over its own connection, so this can arrive after a newer heartbeat.
                status.mode = previous.mode
        node_statuses[key] = (now, status)
    return True


def record_log(entry: NodeLog) -> bool:
    """Add a message from the log of a known node to the log of this server."""
    if get_node(entry.node, entry.name) is None:
        return False
    if entry.dropped:
        logger.warning("%s node %s could not deliver %s earlier log messages", entry.node, entry.name, entry.dropped)
    # The node holds messages while its network is down, so its uptime tells when this happened.
    logger.info("%s node %s: %s (uptime %.3f s)", entry.node, entry.name, entry.message, entry.uptime_ms / 1000)
    return True


async def sync_node(node_type: str, name: str) -> None:
    """Bring the settings of an adopted node in line with the server's, unless they are known to match.

    Runs after every heartbeat, so a failed attempt is repeated at the next one.
    """
    key = (node_type, name)
    node = get_node(node_type, name)
    if node is None or not node["adopted"]:
        return
    filters = beacon_filters()
    with node_state_lock:
        if node_synced.get(key) == filters:
            return
    try:
        saved = await read_settings(node)
        if not is_node(saved, node_type, name):
            raise HTTPException(status_code=409, detail=f"The device at {node['ip_address']} is not {name}")
        wanted: dict[str, Any] = {"heartbeat_interval_seconds": heartbeat_interval(node_type), "beacon_filters": filters}
        changes = {setting: value for setting, value in wanted.items() if setting in saved and saved[setting] != value}
        if changes:
            await change_settings(node, changes)
            logger.info("Updated %s on %s node %s", ", ".join(changes), node_type, name)
    except HTTPException as exc:
        with node_state_lock:
            repeated = node_sync_errors.get(key) == exc.detail
            node_sync_errors[key] = exc.detail
        if not repeated:
            logger.warning("%s", exc.detail)
        return
    with node_state_lock:
        node_synced[key] = filters
        node_sync_errors.pop(key, None)


def default_callback_url(node: Node) -> str:
    if CALLBACK_BASE_URL:
        return f"{CALLBACK_BASE_URL}/api/v1/callbacks"
    route = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        route.connect((node["ip_address"], node["api_port"]))
        server_ip = route.getsockname()[0]
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Could not determine a callback address for node {node['name']}: {exc}") from exc
    finally:
        route.close()
    return f"http://{server_ip}:{WEB_PORT}/api/v1/callbacks"


def list_nodes() -> list[dict[str, Any]]:
    now = datetime.now(timezone.utc)
    with connect_db() as db:
        nodes = [_node(row) for row in db.execute("SELECT * FROM devices ORDER BY node_type, name")]
    with node_state_lock:
        for node in nodes:
            key = (node["node_type"], node["name"])
            timeout = heartbeat_timeout(node["node_type"])
            received_at, status = node_statuses.get(key, (None, None))
            age = (now - received_at).total_seconds() if received_at else None
            node["heartbeat_ok"] = age is not None and age <= timeout
            node["heartbeat_age_seconds"] = age
            node["heartbeat_timeout_seconds"] = timeout
            node["status"] = status.model_dump(mode="json") if status else None
            node["firmware_version"] = node_firmware.get(key)
    return nodes


def remove_node(node_type: str, name: str) -> bool:
    with connect_db() as db:
        removed = db.execute("DELETE FROM devices WHERE node_type=? AND name=?", (node_type, name)).rowcount > 0
    if removed:
        with node_state_lock:
            for state in _NODE_STATE:
                state.pop((node_type, name), None)
    return removed


async def pulse_node(node_type: str, name: str, output: str) -> None:
    node = get_node(node_type, name)
    if node is None or not node["adopted"]:
        raise HTTPException(status_code=404, detail="Node not found")
    # The address may have been handed to another device since the node was last seen.
    if not is_node(await read_settings(node), node_type, name):
        raise HTTPException(status_code=502, detail=f"The device at {node['ip_address']} is not {name}")
    await pulse(node, output)
    logger.info("Sent a pulse to the %s of %s node %s", output, node_type, name)


def _wanted_callbacks(node: dict[str, Any], current: dict[str, str], supplied: dict[str, str], adopting: bool) -> dict[str, str]:
    """The callback URL for each topic that has to change on the node."""
    unknown = supplied.keys() - current.keys()
    if unknown:
        raise HTTPException(status_code=422, detail=f"{node['name']} has no topic {', '.join(sorted(unknown))}")
    wanted = dict(supplied)
    if adopting:
        for topic in current:
            if not wanted.get(topic):
                wanted[topic] = node["callbacks"].get(topic) or default_callback_url(node)
    return {topic: url for topic, url in wanted.items() if url != current[topic]}


async def force_adopt(ip_address: str, api_port: int) -> dict[str, Any]:
    """Adopt the node at this address in any mode, also if it now belongs to another server."""
    # Its type and name are not known yet, so errors show the address.
    device = {"node_type": "", "name": ip_address, "ip_address": ip_address, "api_port": api_port}
    current = await read_settings(device)
    try:
        identity = NodeIdentity.model_validate(current)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=f"The device at {ip_address} is not a node") from exc
    node_type, name = identity.node, identity.name
    device.update(node_type=node_type, name=name)
    with saving_node(node_type, name):
        known = get_node(node_type, name)
        if known and (known["ip_address"], known["api_port"]) != (ip_address, api_port) and await _answers(known):
            raise HTTPException(status_code=409, detail=f"Another {node_type} node named {name} answers at {known['ip_address']}. "
                                                        "Give one of them another name first.")
        filters = beacon_filters()
        wanted = {
            # Every topic, because the node can still have the URLs of another server.
            "callbacks": dict.fromkeys(current["callbacks"], default_callback_url(device)),
            "heartbeat_interval_seconds": heartbeat_interval(node_type),
            "beacon_filters": filters,
            "adopted": True,
        }
        saved = await change_settings(device, {setting: value for setting, value in wanted.items() if setting in current})
        with connect_db() as db:
            db.execute("""
                INSERT INTO devices(node_type, name, ip_address, api_port, callbacks, adopted) VALUES (?, ?, ?, ?, ?, 1)
                ON CONFLICT(node_type, name) DO UPDATE SET ip_address=excluded.ip_address, api_port=excluded.api_port,
                    callbacks=excluded.callbacks, adopted=1, last_seen=CURRENT_TIMESTAMP
            """, (node_type, name, ip_address, api_port, json.dumps(saved["callbacks"])))
        with node_state_lock:
            node_synced[node_type, name] = filters
    logger.info("Force-adopted %s node %s at %s:%s", node_type, name, ip_address, api_port)
    return get_node(node_type, name) or {}


async def _answers(node: dict[str, Any]) -> bool:
    """Whether a known node can still be reached at its saved address."""
    try:
        return is_node(await read_settings(node), node["node_type"], node["name"])
    except HTTPException:
        return False


async def update_node(node_type: str, name: str, settings: NodeSettings) -> dict[str, Any]:
    node = get_node(node_type, name)
    if node is None:
        raise HTTPException(status_code=404, detail="Node not found")
    if settings.name is None and settings.callbacks is None and settings.adopted is None:
        raise HTTPException(status_code=422, detail="Provide at least one setting to update")
    new_name = settings.name or name
    if new_name != name and get_node(node_type, new_name):
        raise HTTPException(status_code=409, detail="That name is already in use")

    current = await read_settings(node)
    # The address may have been handed to another device since the node was last seen.
    if not is_node(current, node_type, name):
        raise HTTPException(status_code=409, detail=f"The device at {node['ip_address']} is not {name}")

    adopting = settings.adopted is True and not node["adopted"]
    changes: dict[str, Any] = {}
    if new_name != name:
        changes["name"] = new_name
    callbacks = _wanted_callbacks(node, current["callbacks"], settings.callbacks or {}, adopting)
    if callbacks:
        changes["callbacks"] = callbacks
    filters = beacon_filters()
    if adopting:
        wanted = {"heartbeat_interval_seconds": heartbeat_interval(node_type), "beacon_filters": filters}
        changes.update({setting: value for setting, value in wanted.items() if setting in current and current[setting] != value})
    if settings.adopted is not None and settings.adopted != current.get("adopted"):
        changes["adopted"] = settings.adopted
    saved = await change_settings(node, changes) if changes else current

    adopted = node["adopted"] if settings.adopted is None else int(settings.adopted)
    with connect_db() as db:
        try:
            db.execute("UPDATE devices SET name=?, callbacks=?, adopted=? WHERE node_type=? AND name=?",
                       (new_name, json.dumps(saved["callbacks"]), adopted, node_type, name))
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail="That name is already in use") from exc
    with node_state_lock:
        if new_name != name:
            for state in _NODE_STATE:
                if (node_type, name) in state:
                    state[node_type, new_name] = state.pop((node_type, name))
        if adopting:
            node_synced[node_type, new_name] = filters
    if changes:
        logger.info("Changed %s on %s node %s", ", ".join(changes), node_type, name)
    updated = get_node(node_type, new_name)
    if updated is None:
        raise HTTPException(status_code=404, detail="Node not found")
    return updated
