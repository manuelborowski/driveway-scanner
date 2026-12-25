"""Firmware versions reported by scanner and garage nodes."""

import threading
import time
from typing import Any

import httpx

# How long a version is trusted before the node is asked again, so that newly flashed firmware shows up.
RECHECK_SECONDS = 30
MAX_VERSION_LENGTH = 32
# The field holding the version in each node type's GET /api/v1/status.
_VERSION_FIELDS = {"scanner": "firmware_version", "garage": "version"}

# Time of the last check and the version it gave, by node type and name. None if the node reported no version.
_versions: dict[tuple[str, str], tuple[float, str | None]] = {}
_versions_lock = threading.Lock()


def get_firmware(node_type: str, name: str) -> str | None:
    with _versions_lock:
        return _versions.get((node_type, name), (0, None))[1]


def record_firmware(node_type: str, name: str, version: str | None) -> None:
    with _versions_lock:
        _versions[node_type, name] = (time.monotonic(), version)


def forget_firmware(node_type: str, name: str) -> None:
    with _versions_lock:
        _versions.pop((node_type, name), None)


def rename_firmware(node_type: str, name: str, new_name: str) -> None:
    with _versions_lock:
        if (node_type, name) in _versions:
            _versions[node_type, new_name] = _versions.pop((node_type, name))


def _read_version(node_type: str, name: str, ip_address: str, api_port: int) -> str | None:
    response = httpx.get(f"http://{ip_address}:{api_port}/api/v1/status", timeout=4)
    response.raise_for_status()
    status: Any = response.json()
    if not isinstance(status, dict):
        raise ValueError("The status is not a JSON object")
    # Only garage nodes include their name in the status.
    if node_type == "garage" and status.get("hostname") != name:
        raise ValueError("Another device answered")
    version = status.get(_VERSION_FIELDS[node_type])
    return version if isinstance(version, str) and 0 < len(version) <= MAX_VERSION_LENGTH else None


def check_firmware(node_type: str, name: str, ip_address: str, api_port: int) -> None:
    """Ask a node for its version, unless that was done recently. Call this when the node has just been heard from."""
    key = (node_type, name)
    now = time.monotonic()
    with _versions_lock:
        previous = _versions.get(key)
        if previous and now - previous[0] < RECHECK_SECONDS:
            return
        # Claim the check, so that announcements arriving meanwhile do not start another.
        claim = (now, previous[1] if previous else None)
        _versions[key] = claim
    try:
        result = (time.monotonic(), _read_version(node_type, name, ip_address, api_port))
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        # Keep the last known version and try again the next time the node is heard from.
        result = (now - RECHECK_SECONDS, claim[1])
    with _versions_lock:
        # Leave the entry alone if the node was removed, renamed or reported its version in the meantime.
        if _versions.get(key) is claim:
            _versions[key] = result


def check_firmware_in_background(node_type: str, name: str, ip_address: str, api_port: int) -> None:
    threading.Thread(target=check_firmware, args=(node_type, name, ip_address, api_port), daemon=True).start()
