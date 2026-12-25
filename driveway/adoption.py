"""UDP multicast listener for scanner and garage node announcements."""

import json
import logging
import socket
import sqlite3
import threading
from ipaddress import IPv4Address
from typing import Any

from driveway.config import ADOPT_GROUP, ADOPT_INTERFACE, ADOPT_PORT
from driveway.database import connect_db
from driveway.firmware import check_firmware_in_background
from driveway.garage_service import API_PORT, HOSTNAME_PATTERN, record_announcement
from driveway.orphans import remove_orphan_in_background

logger = logging.getLogger("driveway.adoption")


def record_garage_adoption(packet: dict[str, Any], address: tuple[str, int]) -> bool:
    hostname = packet.get("hostname")
    if not isinstance(hostname, str) or not HOSTNAME_PATTERN.fullmatch(hostname):
        return False
    try:
        ip_address = str(IPv4Address(packet.get("ip") or address[0]))
    except ValueError:
        return False
    with connect_db() as db:
        saved = db.execute("SELECT 1 FROM garage_nodes WHERE hostname=? AND adopted=1", (hostname,)).fetchone()
    if saved:
        remove_orphan_in_background("garage", hostname, ip_address, API_PORT)
        return True
    record_announcement(hostname, ip_address)
    check_firmware_in_background("garage", hostname, ip_address, API_PORT)
    return True


def record_scanner_adoption(packet: dict[str, Any], address: tuple[str, int]) -> bool:
    scanner_id = packet.get("scanner_id")
    ip_address = packet.get("ip_address") or address[0]
    api_port = packet.get("api_port", 80)
    if not isinstance(scanner_id, str) or not scanner_id.strip():
        return False
    try:
        api_port = int(api_port)
        socket.inet_aton(str(ip_address))
        if not 1 <= api_port <= 65535:
            return False
    except (ValueError, OSError, TypeError):
        return False
    scanner_id = scanner_id.strip()
    with connect_db() as db:
        saved = db.execute("SELECT 1 FROM nodes WHERE scanner_id=? AND adopted=1", (scanner_id,)).fetchone()
    if saved:
        remove_orphan_in_background("scanner", scanner_id, str(ip_address), api_port)
        return True
    with connect_db() as db:
        db.execute("""
            INSERT INTO nodes(scanner_id, ip_address, api_port) VALUES (?, ?, ?)
            ON CONFLICT(scanner_id) DO UPDATE SET ip_address=excluded.ip_address,
                api_port=excluded.api_port, last_seen=CURRENT_TIMESTAMP
        """, (scanner_id, str(ip_address), api_port))
    check_firmware_in_background("scanner", scanner_id, str(ip_address), api_port)
    return True


def record_adoption(packet: Any, address: tuple[str, int]) -> bool:
    """Store an announcement by its node type, "scanner" or "garage"."""
    node_type = packet.get("node") if isinstance(packet, dict) else None
    if node_type == "scanner":
        return record_scanner_adoption(packet, address)
    if node_type == "garage":
        return record_garage_adoption(packet, address)
    return False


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
                if record_adoption(packet, address):
                    logger.info("Heard announcement of node %s at %s:%s", packet.get("scanner_id") or packet.get("hostname"),
                                packet.get("ip_address") or packet.get("ip"), packet.get("api_port", 80))
                else:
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
