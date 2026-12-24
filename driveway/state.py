"""Volatile state for received beacon observations."""

import threading
from collections import deque
from datetime import datetime
from typing import Any

received_beacons: deque[dict[str, Any]] = deque(maxlen=1000)
received_beacons_lock = threading.Lock()
node_heartbeats: dict[str, datetime] = {}
node_heartbeats_lock = threading.Lock()
