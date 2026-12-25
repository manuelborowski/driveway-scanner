"""Garage node storage, settings requests and reported status."""

import asyncio
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import HTTPException

from driveway.config import GARAGE_HEARTBEAT_TIMEOUT_SECONDS
from driveway.database import connect_db
from driveway.firmware import forget_firmware, get_firmware, record_firmware
from driveway.node_service import server_base_url
from driveway.schemas import GarageNodeSettings, GarageStatus
from driveway.state import garage_statuses, garage_statuses_lock

# Garage nodes have one destination per topic. Logging has no receiver on this server, so it stays empty by default.
TOPICS = ("port", "light", "heartbeat", "logging")
DEFAULT_TOPICS = ("port", "light", "heartbeat")
API_PORT = 80
BUSY_RETRIES = 2
BUSY_RETRY_SECONDS = 1.2
# A custom name, or the default "garage-xx:xx:xx".
HOSTNAME_PATTERN = re.compile(r"[A-Za-z0-9:-]{1,32}")


def column(topic: str) -> str:
    return f"{topic}_callback_url"


def record_announcement(hostname: str, ip_address: str) -> None:
    with connect_db() as db:
        db.execute("""
            INSERT INTO garage_nodes(hostname, ip_address) VALUES (?, ?)
            ON CONFLICT(hostname) DO UPDATE SET ip_address=excluded.ip_address, last_seen=CURRENT_TIMESTAMP
        """, (hostname, ip_address))


def record_status(status: GarageStatus) -> bool:
    """Keep the latest snapshot of a known node and follow it to a new IP address."""
    with connect_db() as db:
        known = db.execute("UPDATE garage_nodes SET ip_address=?, last_seen=CURRENT_TIMESTAMP WHERE hostname=?",
                           (str(status.ip), status.hostname)).rowcount > 0
    if known:
        record_firmware("garage", status.hostname, status.version)
        with garage_statuses_lock:
            previous = garage_statuses.get(status.hostname)
            # Each topic has its own connection, so a door or light snapshot can arrive after a newer heartbeat.
            if previous and status.topic != "heartbeat" and previous[1].uptime_s >= status.uptime_s:
                status.mode = previous[1].mode
            garage_statuses[status.hostname] = (datetime.now(timezone.utc), status)
    return known


def list_garage_nodes() -> list[dict[str, Any]]:
    now = datetime.now(timezone.utc)
    with connect_db() as db:
        nodes = [dict(row) for row in db.execute("SELECT * FROM garage_nodes ORDER BY hostname")]
    with garage_statuses_lock:
        for node in nodes:
            received_at, status = garage_statuses.get(node["hostname"], (None, None))
            age = (now - received_at).total_seconds() if received_at else None
            node["heartbeat_ok"] = age is not None and age <= GARAGE_HEARTBEAT_TIMEOUT_SECONDS
            node["heartbeat_age_seconds"] = age
            node["heartbeat_timeout_seconds"] = GARAGE_HEARTBEAT_TIMEOUT_SECONDS
            node["status"] = status.model_dump(include={"mode", "port", "out_relais_light"}) if status else None
            node["firmware_version"] = get_firmware("garage", node["hostname"])
    return nodes


def remove_garage_node(hostname: str) -> bool:
    with connect_db() as db:
        removed = db.execute("DELETE FROM garage_nodes WHERE hostname=?", (hostname,)).rowcount > 0
    if removed:
        with garage_statuses_lock:
            garage_statuses.pop(hostname, None)
        forget_firmware("garage", hostname)
    return removed


async def request_node(client: httpx.AsyncClient, method: str, path: str, data: dict[str, str] | None = None) -> dict[str, Any]:
    """Call the node, retrying while its door relay is on (HTTP 503, for about a second)."""
    response = await client.request(method, path, data=data)
    for _ in range(BUSY_RETRIES):
        if response.status_code != 503:
            break
        await asyncio.sleep(BUSY_RETRY_SECONDS)
        response = await client.request(method, path, data=data)
    response.raise_for_status()
    return response.json()


async def send_garage_settings(node: sqlite3.Row, urls: dict[str, str], adopted: bool | None) -> None:
    hostname = node["hostname"]
    try:
        async with httpx.AsyncClient(base_url=f"http://{node['ip_address']}:{API_PORT}", timeout=4) as client:
            status = await request_node(client, "GET", "/api/v1/status")
            # The address may have been handed to another device since the node was last seen.
            if status.get("hostname") != hostname:
                raise HTTPException(status_code=409, detail=f"The device at {node['ip_address']} is not {hostname}")
            mode = status.get("mode")
            if adopted and not node["adopted"] and mode == "test":
                raise HTTPException(status_code=409, detail=f"{hostname} is in test mode. End the test before adopting it.")
            for topic, url in urls.items():
                if topic != "heartbeat":
                    await request_node(client, "POST", "/api/v1/subscribe", {"topic": topic, "url": url})
            if adopted is True and mode == "orphan":
                await request_node(client, "POST", "/api/v1/mode", {"mode": "active"})
            elif adopted is False and mode != "orphan":
                await request_node(client, "POST", "/api/v1/mode", {"mode": "orphan"})
            # Subscribing sends a snapshot at once. Do this last, so that it reports the new mode.
            if "heartbeat" in urls:
                await request_node(client, "POST", "/api/v1/subscribe", {"topic": "heartbeat", "url": urls["heartbeat"]})
    except (httpx.HTTPError, ValueError, AttributeError) as exc:
        reason = str(exc) or type(exc).__name__
        raise HTTPException(status_code=502, detail=f"Could not update garage node {hostname}: {reason}") from exc


async def update_garage_node(hostname: str, settings: GarageNodeSettings) -> dict[str, Any]:
    with connect_db() as db:
        node = db.execute("SELECT * FROM garage_nodes WHERE hostname=?", (hostname,)).fetchone()
    if node is None:
        raise HTTPException(status_code=404, detail="Garage node not found")
    supplied = {topic: getattr(settings, column(topic)) for topic in TOPICS}
    if settings.adopted is None and all(url is None for url in supplied.values()):
        raise HTTPException(status_code=422, detail="Provide at least one setting to update")

    urls = {topic: node[column(topic)] if url is None else url for topic, url in supplied.items()}
    adopting = settings.adopted is True and not node["adopted"]
    if adopting and any(not urls[topic] for topic in DEFAULT_TOPICS):
        callback_url = f"{server_base_url(node['ip_address'], API_PORT, hostname)}/api/v1/callbacks/garage"
        for topic in DEFAULT_TOPICS:
            urls[topic] = urls[topic] or callback_url
    # An empty URL is sent only to end a subscription made here. The node may have others that it does not report.
    changes = {topic: url for topic, url in urls.items()
               if url != node[column(topic)] or (url and (adopting or supplied[topic] is not None))}
    await send_garage_settings(node, changes, settings.adopted)

    adopted = node["adopted"] if settings.adopted is None else int(settings.adopted)
    with connect_db() as db:
        db.execute("""
            UPDATE garage_nodes SET port_callback_url=?, light_callback_url=?, heartbeat_callback_url=?,
                logging_callback_url=?, adopted=? WHERE hostname=?
        """, (*(urls[topic] for topic in TOPICS), adopted, hostname))
        updated = db.execute("SELECT * FROM garage_nodes WHERE hostname=?", (hostname,)).fetchone()
    if updated is None:
        raise HTTPException(status_code=404, detail="Garage node not found")
    return dict(updated)
