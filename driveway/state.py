"""Volatile state for received beacon observations and node status."""

import threading
from collections import deque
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
