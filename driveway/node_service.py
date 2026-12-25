"""Node settings requests and callback URL defaults."""

import logging
import socket
import sqlite3
from typing import Any
from datetime import datetime, timezone

import httpx
from fastapi import HTTPException

from driveway.config import CALLBACK_BASE_URL, WEB_PORT
from driveway.config import HEARTBEAT_TIMEOUT_SECONDS, NODE_HEARTBEAT_INTERVAL_SECONDS
from driveway.database import connect_db
from driveway.firmware import check_firmware, forget_firmware, get_firmware, rename_firmware
from driveway.schemas import Heartbeat, NodeSettings
from driveway.state import node_beacons, node_heartbeats, node_heartbeats_lock

logger = logging.getLogger("driveway.nodes")


def all_beacons() -> list[dict[str, Any]]:
    with connect_db() as db:
        return [dict(row) for row in db.execute("SELECT mac_address, min_rssi FROM beacons ORDER BY mac_address")]


def node_url(node: sqlite3.Row | dict[str, Any]) -> str:
    return f"http://{node['ip_address']}:{node['api_port']}"


async def send_node_settings(node: sqlite3.Row | dict[str, Any], settings: dict[str, Any], beacon_filters: list[dict[str, Any]] | None = None) -> None:
    payload = dict(settings)
    if beacon_filters is not None:
        payload["beacon_filters"] = beacon_filters
    try:
        async with httpx.AsyncClient(timeout=4) as client:
            response = await client.patch(f"{node_url(node)}/api/v1/settings", json=payload)
            response.raise_for_status()
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"Could not update node {node['scanner_id']}: {exc}") from exc


def record_heartbeat(heartbeat: Heartbeat) -> None:
    now = datetime.now(timezone.utc)
    with node_heartbeats_lock:
        previous = node_heartbeats.get(heartbeat.scanner_id)
        if previous:
            received_at, uptime = previous
            # The second check catches a node that was off for longer than its earlier uptime.
            if heartbeat.uptime_seconds < uptime or heartbeat.uptime_seconds < (now - received_at).total_seconds():
                node_beacons.pop(heartbeat.scanner_id, None)
        node_heartbeats[heartbeat.scanner_id] = (now, heartbeat.uptime_seconds)


async def read_node_settings(node: dict[str, Any]) -> dict[str, Any] | None:
    """Return the settings saved on the node, or None if another device or nothing answers at its address."""
    try:
        async with httpx.AsyncClient(timeout=4) as client:
            response = await client.get(f"{node_url(node)}/api/v1/settings")
            response.raise_for_status()
            saved = response.json()
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        return None
    return saved if isinstance(saved, dict) and saved.get("scanner_id") == node["scanner_id"] else None


async def sync_node_beacons(scanner_id: str, source_ip: str | None) -> None:
    """Bring an adopted node's saved beacons in line with the server's, unless they are known to match.

    Runs after every heartbeat, so a failed attempt is repeated at the next one.
    """
    with connect_db() as db:
        row = db.execute("SELECT * FROM nodes WHERE scanner_id=? AND adopted=1", (scanner_id,)).fetchone()
    if row is None:
        return
    filters = all_beacons()
    with node_heartbeats_lock:
        if node_beacons.get(scanner_id) == filters:
            return
    # An adopted node does not announce itself, so after a power-up only its heartbeat shows a new IP address.
    for ip_address in dict.fromkeys(filter(None, (source_ip, row["ip_address"]))):
        node = {**dict(row), "ip_address": ip_address}
        saved = await read_node_settings(node)
        if saved is not None:
            break
    else:
        logger.warning("Could not check the beacons on node %s: no answer from it", scanner_id)
        return
    if ip_address != row["ip_address"]:
        with connect_db() as db:
            db.execute("UPDATE nodes SET ip_address=? WHERE scanner_id=?", (ip_address, scanner_id))
        logger.info("Node %s moved from %s to %s", scanner_id, row["ip_address"], ip_address)
    if saved.get("beacon_filters") != filters:
        try:
            await send_node_settings(node, {}, filters)
        except HTTPException as exc:
            logger.warning("%s", exc.detail)
            return
        logger.info("Updated the beacons on node %s", scanner_id)
    with node_heartbeats_lock:
        node_beacons[scanner_id] = filters


def check_node_firmware(scanner_id: str) -> None:
    with connect_db() as db:
        node = db.execute("SELECT ip_address, api_port FROM nodes WHERE scanner_id=?", (scanner_id,)).fetchone()
    if node is not None:
        check_firmware("scanner", scanner_id, node["ip_address"], node["api_port"])


def server_base_url(ip_address: str, api_port: int, name: str) -> str:
    if CALLBACK_BASE_URL:
        return CALLBACK_BASE_URL
    route = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        route.connect((ip_address, api_port))
        server_ip = route.getsockname()[0]
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Could not determine a callback address for node {name}: {exc}") from exc
    finally:
        route.close()
    return f"http://{server_ip}:{WEB_PORT}"


def default_callback_urls_for_node(node: sqlite3.Row | dict[str, Any]) -> dict[str, str]:
    base_url = server_base_url(node["ip_address"], node["api_port"], node["scanner_id"])
    return {
        "beacon_callback_url": f"{base_url}/api/v1/callbacks/beacon",
        "heartbeat_callback_url": f"{base_url}/api/v1/callbacks/heartbeat",
    }


def list_nodes() -> list[dict[str, Any]]:
    now = datetime.now(timezone.utc)
    with connect_db() as db:
        nodes = [dict(row) for row in db.execute("SELECT * FROM nodes ORDER BY scanner_id")]
    for node in nodes:
        if not node["beacon_callback_url"] or not node["heartbeat_callback_url"]:
            try:
                defaults = default_callback_urls_for_node(node)
                for key, value in defaults.items():
                    if not node[key]:
                        node[key] = value
            except HTTPException:
                pass
    with node_heartbeats_lock:
        for node in nodes:
            last_heartbeat, _ = node_heartbeats.get(node["scanner_id"], (None, None))
            age = (now - last_heartbeat).total_seconds() if last_heartbeat else None
            node["heartbeat_ok"] = age is not None and age <= HEARTBEAT_TIMEOUT_SECONDS
            node["heartbeat_age_seconds"] = age
            node["heartbeat_timeout_seconds"] = HEARTBEAT_TIMEOUT_SECONDS
            node["firmware_version"] = get_firmware("scanner", node["scanner_id"])
    return nodes


def remove_node(scanner_id: str) -> bool:
    with connect_db() as db:
        removed = db.execute("DELETE FROM nodes WHERE scanner_id=?", (scanner_id,)).rowcount > 0
    if removed:
        with node_heartbeats_lock:
            node_heartbeats.pop(scanner_id, None)
            node_beacons.pop(scanner_id, None)
        forget_firmware("scanner", scanner_id)
    return removed


async def update_node(scanner_id: str, settings: NodeSettings) -> dict[str, Any]:
    with connect_db() as db:
        node = db.execute("SELECT * FROM nodes WHERE scanner_id=?", (scanner_id,)).fetchone()
        if node is None:
            raise HTTPException(status_code=404, detail="Node not found")
        new_id = settings.scanner_id.strip() if settings.scanner_id is not None else node["scanner_id"]
        new_beacon_url = settings.beacon_callback_url.strip() if settings.beacon_callback_url is not None else node["beacon_callback_url"]
        new_heartbeat_url = settings.heartbeat_callback_url.strip() if settings.heartbeat_callback_url is not None else node["heartbeat_callback_url"]
        new_adopted = settings.adopted if settings.adopted is not None else bool(node["adopted"])
        payload: dict[str, Any] = {}
        if settings.scanner_id is not None:
            if not new_id:
                raise HTTPException(status_code=422, detail="Scanner ID cannot be blank")
            payload["scanner_id"] = new_id
        if settings.beacon_callback_url is not None:
            payload["beacon_callback_url"] = new_beacon_url
        if settings.heartbeat_callback_url is not None:
            payload["heartbeat_callback_url"] = new_heartbeat_url
        if settings.adopted is True and (not new_beacon_url or not new_heartbeat_url):
            defaults = default_callback_urls_for_node(node)
            new_beacon_url = new_beacon_url or defaults["beacon_callback_url"]
            new_heartbeat_url = new_heartbeat_url or defaults["heartbeat_callback_url"]
            payload["beacon_callback_url"] = new_beacon_url
            payload["heartbeat_callback_url"] = new_heartbeat_url
        if settings.adopted is not None:
            payload["adopted"] = settings.adopted
        if settings.adopted is True:
            payload["heartbeat_interval_seconds"] = NODE_HEARTBEAT_INTERVAL_SECONDS
        if not payload:
            raise HTTPException(status_code=422, detail="Provide at least one setting to update")
        if new_id != scanner_id and db.execute("SELECT 1 FROM nodes WHERE scanner_id=?", (new_id,)).fetchone():
            raise HTTPException(status_code=409, detail="That scanner ID is already in use")
        filters = all_beacons() if settings.adopted is True else None
        await send_node_settings(node, payload, filters)
        db.execute("""
            UPDATE nodes SET scanner_id=?, beacon_callback_url=?, heartbeat_callback_url=?, adopted=?
            WHERE scanner_id=?
        """, (new_id, new_beacon_url, new_heartbeat_url, int(new_adopted), scanner_id))
        result = db.execute("SELECT * FROM nodes WHERE scanner_id=?", (new_id,)).fetchone()
        updated = dict(result)
    with node_heartbeats_lock:
        if new_id != scanner_id:
            node_beacons.pop(scanner_id, None)
            if scanner_id in node_heartbeats:
                node_heartbeats[new_id] = node_heartbeats.pop(scanner_id)
        if filters is not None:
            node_beacons[new_id] = filters
    if new_id != scanner_id:
        rename_firmware("scanner", scanner_id, new_id)
    return updated
