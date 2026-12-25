"""Volatile state for received beacon observations and node status."""

import threading
from collections import Counter, deque
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

from driveway.schemas import GarageStatus

received_beacons: deque[dict[str, Any]] = deque(maxlen=1000)
received_beacons_lock = threading.Lock()
# Receipt time and reported uptime in seconds of each scanner node's latest heartbeat.
node_heartbeats: dict[str, tuple[datetime, int]] = {}
# Beacon filters each scanner node is known to have saved. Absent after a power-up, until they are checked again.
node_beacons: dict[str, list[dict[str, Any]]] = {}
node_heartbeats_lock = threading.Lock()
garage_statuses: dict[str, tuple[datetime, GarageStatus]] = {}
garage_statuses_lock = threading.Lock()
# Settings requests started so far and still running, by node type and name. If one started or is running since a node
# was asked for its mode, the answer may be out of date.
node_saves: Counter[tuple[str, str]] = Counter()
nodes_saving: Counter[tuple[str, str]] = Counter()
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
