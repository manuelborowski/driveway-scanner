"""UDP multicast listener for node announcements."""

import json
import logging
import socket
import sqlite3
import threading
from typing import Any

from driveway.config import ADOPT_GROUP, ADOPT_INTERFACE, ADOPT_PORT
from driveway.node_service import get_node, record_announcement
from driveway.orphans import remove_orphan_in_background
from driveway.schemas import Announcement

logger = logging.getLogger("driveway.adoption")


def record_adoption(packet: Any) -> Announcement | None:
    """Store an announcement of any node type. Returns None if it is invalid."""
    try:
        announcement = Announcement.model_validate(packet)
    except ValueError:
        return None
    node = get_node(announcement.node, announcement.name)
    if node and node["adopted"]:
        remove_orphan_in_background(announcement.node, announcement.name, str(announcement.ip_address), announcement.api_port)
    else:
        record_announcement(announcement)
        # A node repeats its announcement every few seconds until it is adopted.
        if node is None:
            logger.info("Found new %s node %s at %s:%s", announcement.node, announcement.name,
                        announcement.ip_address, announcement.api_port)
    return announcement


def get_adoption_interfaces() -> list[str]:
    if ADOPT_INTERFACE:
        return [ADOPT_INTERFACE]
    try:
        import psutil

        addresses = {
            item.address for items in psutil.net_if_addrs().values() for item in items
            if item.family == socket.AF_INET and not item.address.startswith("127.")
        }
        if addresses:
            return sorted(addresses)
    except ImportError:
        pass
    try:
        return sorted({item[4][0] for item in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
                       if not item[4][0].startswith("127.")}) or ["0.0.0.0"]
    except OSError:
        return ["0.0.0.0"]


def adoption_listener(stop_event: threading.Event) -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind(("", ADOPT_PORT))
        interfaces = get_adoption_interfaces()
        joined = []
        for interface in interfaces:
            try:
                membership = socket.inet_aton(ADOPT_GROUP) + socket.inet_aton(interface)
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, membership)
                joined.append(interface)
            except OSError as exc:
                logger.warning("Could not join adoption multicast on %s: %s", interface, exc)
        if not joined and interfaces != ["0.0.0.0"]:
            try:
                membership = socket.inet_aton(ADOPT_GROUP) + socket.inet_aton("0.0.0.0")
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, membership)
                joined.append("0.0.0.0 (default interface)")
            except OSError as exc:
                logger.error("Could not join adoption multicast on any interface: %s", exc)
                return
        sock.settimeout(1)
        logger.info("Listening for node adoption on %s:%s via interface(s) %s", ADOPT_GROUP, ADOPT_PORT, ", ".join(joined))
        while not stop_event.is_set():
            try:
                data, address = sock.recvfrom(2048)
                packet = json.loads(data.decode("utf-8"))
                if record_adoption(packet) is None:
                    logger.warning("Ignored invalid adoption packet from %s: %r", address, packet)
            except socket.timeout:
                continue
            except (UnicodeDecodeError, json.JSONDecodeError, sqlite3.Error) as exc:
                logger.warning("Could not parse adoption packet from %s: %s", address, exc)
                continue
    except OSError as exc:
        if not stop_event.is_set():
            logger.exception("Adoption listener unavailable on UDP %s: %s", ADOPT_PORT, exc)
    finally:
        sock.close()
