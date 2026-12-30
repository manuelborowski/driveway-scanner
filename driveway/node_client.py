"""Requests to the HTTP API of the nodes."""

import asyncio
import sqlite3
from typing import Any

import httpx
from fastapi import HTTPException


TIMEOUT_SECONDS = 4
BUSY_RETRIES = 2
BUSY_RETRY_SECONDS = 1.2

Node = sqlite3.Row | dict[str, Any]


def is_node(settings: dict[str, Any], node_type: str, name: str) -> bool:
    return settings.get("node") == node_type and settings.get("name") == name


def _error(node: Node, reason: str, status_code: int = 502) -> HTTPException:
    # The type of a node is unknown until it has answered at an address that the user entered.
    label = f"{node['node_type']} node" if node["node_type"] else "the node at"
    return HTTPException(status_code=status_code, detail=f"Could not update {label} {node['name']}: {reason}")


async def _request(node: Node, method: str, path: str, json: dict[str, Any] | None = None) -> httpx.Response:
    """Call a node, retrying while it is busy (HTTP 503). A garage node is while its door relay is on, for about a second."""
    async with httpx.AsyncClient(base_url=f"http://{node['ip_address']}:{node['api_port']}", timeout=TIMEOUT_SECONDS) as client:
        response = await client.request(method, path, json=json)
        for _ in range(BUSY_RETRIES):
            if response.status_code != 503:
                break
            await asyncio.sleep(BUSY_RETRY_SECONDS)
            response = await client.request(method, path, json=json)
    return response


def _settings(response: httpx.Response) -> dict[str, Any]:
    response.raise_for_status()
    settings = response.json()
    if not isinstance(settings, dict) or not isinstance(settings.get("callbacks"), dict):
        raise ValueError("its settings are not valid")
    return settings


async def read_settings(node: Node) -> dict[str, Any]:
    """Read the settings of the device at the node's address. Check with is_node() that it is the right one."""
    try:
        return _settings(await _request(node, "GET", "/api/v1/settings"))
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
        raise _error(node, str(exc) or type(exc).__name__) from exc


async def read_status(node: Node) -> dict[str, Any]:
    """Read the current status of a node. Check with is_node() that it is the right one."""
    try:
        response = await _request(node, "GET", "/api/v1/status")
        response.raise_for_status()
        status = response.json()
        if not isinstance(status, dict):
            raise ValueError("its status is not valid")
        return status
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
        raise _error(node, str(exc) or type(exc).__name__) from exc


async def pulse(node: Node, output: str) -> None:
    """Send a pulse to the port or light of a garage node. The node decides what it does."""
    try:
        response = await _request(node, "POST", f"/api/v1/{output}?action=pulse")
        if response.status_code == 503:
            raise _error(node, "it is in test mode or updating its firmware. Try again later.", 409)
        response.raise_for_status()
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        raise _error(node, str(exc) or type(exc).__name__) from exc


async def change_settings(node: Node, changes: dict[str, Any]) -> dict[str, Any]:
    """Change settings of a node and return all its settings."""
    try:
        response = await _request(node, "PATCH", "/api/v1/settings", changes)
        if response.status_code == 503:
            raise _error(node, "it is busy or in test mode. Try again later.", 409)
        if response.status_code == 400:
            body = response.json()
            raise _error(node, f"it refused the settings ({body.get('error') if isinstance(body, dict) else 'HTTP 400'})")
        return _settings(response)
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
        raise _error(node, str(exc) or type(exc).__name__) from exc
