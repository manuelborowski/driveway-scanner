"""Volatile state for received beacon observations and node status."""

import threading
from collections import Counter, deque
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from driveway.schemas import NodeStatus

received_beacons: deque[dict[str, Any]] = deque(maxlen=1000)
received_beacons_lock = threading.Lock()
# The state of each node, by node type and name.
NodeKey = tuple[str, str]
# Receipt time and content of the latest status callback.
node_statuses: dict[NodeKey, tuple[datetime, NodeStatus]] = {}
# Version in the latest announcement or callback.
node_firmware: dict[NodeKey, str] = {}
# Beacon filters at the time the node's settings were last checked. Absent after a power-up, until they are checked again.
node_synced: dict[NodeKey, list[dict[str, Any]]] = {}
# Why the settings could not be checked, so that a problem is logged once and not after every heartbeat.
node_sync_errors: dict[NodeKey, str] = {}
node_state_lock = threading.Lock()
# Settings requests started so far and still running. If one started or is running since a node
# was asked for its mode, the answer may be out of date.
node_saves: Counter[NodeKey] = Counter()
nodes_saving: Counter[NodeKey] = Counter()
node_saves_lock = threading.Lock()


@contextmanager
def saving_node(node_type: str, name: str) -> Iterator[None]:
    """Keep an announcement from removing a node while its settings are being changed."""
    key = (node_type, name)
    with node_saves_lock:
        node_saves[key] += 1
        nodes_saving[key] += 1
    try:
        yield
    finally:
        with node_saves_lock:
            nodes_saving[key] -= 1
