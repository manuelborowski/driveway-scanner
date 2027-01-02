"""Operate the door and light of the garage when a tag leaves or returns."""

import asyncio
import logging
from typing import Any

from fastapi import HTTPException

from driveway.node_client import is_node, read_status
from driveway.node_service import adopted_nodes, pulse_node
from driveway.presence import TagEvent, garage_control_enabled, set_result

logger = logging.getLogger("driveway.garage")

# A pulse lasts a second, and the node ignores another one until it has ended.
PULSE_SECONDS = 2
# The state changes once the door has left its limit switch.
START_SECONDS = 6
# The opener ignores a pulse, or takes it as a stop, while it is still finishing a movement. Then a second one is needed.
PULSES = 2
# The node reports a door that does not reach its limit switch in 30 seconds as stopped.
DOOR_SECONDS = 35

_lock = asyncio.Lock()
_latest_event = 0


class _NotOperated(Exception):
    """Why the door or light was left as it is."""


async def handle_event(event: TagEvent) -> None:
    """Open the door and switch the light on for a tag that returns, and the opposite for one that leaves."""
    global _latest_event
    if event.event not in ("leaving", "returning"):
        return
    if not garage_control_enabled():
        set_result(event, "Automatic control is off")
        return
    # A newer event ends the wait for the door in an older one.
    _latest_event = event.id
    results = []
    level = logging.INFO
    async with _lock:
        for operate in (_operate_door, _operate_light):
            try:
                results.append(await operate(event))
            except (_NotOperated, HTTPException) as exc:
                results.append(exc.detail.splitlines()[0] if isinstance(exc, HTTPException) else str(exc))
                level = logging.WARNING
    # Both have the same problem if the node cannot be reached.
    result = ". ".join(dict.fromkeys(results))
    set_result(event, result)
    logger.log(level, "%s, %s: %s", event.tag, event.event, result)


async def _status(event: TagEvent) -> tuple[str, dict[str, Any]]:
    """The garage node and its status, if it can be operated."""
    if event.id != _latest_event:
        raise _NotOperated("Replaced by a newer event")
    garages = [node for node in adopted_nodes() if node["node_type"] == "garage"]
    if len(garages) != 1:
        raise _NotOperated(f"There are {len(garages)} garage nodes, instead of one")
    name = garages[0]["name"]
    status = await read_status(garages[0])
    if not is_node(status, "garage", name):
        raise _NotOperated(f"The device at {garages[0]['ip_address']} is not {name}")
    if status.get("mode") != "active":
        raise _NotOperated(f"The garage node is in {status.get('mode')} mode")
    return name, status


async def _operate_door(event: TagEvent) -> str:
    opening = event.event == "returning"
    done, busy = ("open", "opening") if opening else ("closed", "closing")
    name, status = await _status(event)
    if status["port"] == "closing" and opening:
        # The first pulse stops the door, and the second one starts it in the other direction.
        await pulse_node("garage", name, "port")
        await asyncio.sleep(PULSE_SECONDS)
        name, status = await _status(event)
        if status["port"] != "stopped":
            raise _NotOperated(f"Door not opened, because it is {status['port']}")
    elif status["port"] == "opening" and not opening:
        for _ in range(DOOR_SECONDS):
            await asyncio.sleep(1)
            name, status = await _status(event)
            if status["port"] != "opening":
                await asyncio.sleep(PULSE_SECONDS)
                name, status = await _status(event)
                break
    elif status["port"] == "stopped":
        # The direction of the next pulse is not certain.
        raise _NotOperated("Door left as it is, because it is stopped halfway")
    if status["port"] in (done, busy):
        return f"Door already {status['port']}"
    if status["port"] not in (("closed", "stopped") if opening else ("open",)):
        raise _NotOperated(f"Door left as it is, because it is {status['port']}")
    for _ in range(PULSES):
        await pulse_node("garage", name, "port")
        for _ in range(START_SECONDS):
            await asyncio.sleep(1)
            _, status = await _status(event)
            if status["port"] in (done, busy):
                return f"Door {status['port']}"
        # Not if it stopped halfway, because the direction of the next pulse is not certain.
        if status["port"] not in ("open", "closed"):
            break
    raise _NotOperated(f"Door does not move as it should, it is {status['port']}")


async def _operate_light(event: TagEvent) -> str:
    wanted = event.event == "returning"
    name, status = await _status(event)
    text = "on" if wanted else "off"
    if status["out_relais_light"] == wanted:
        return f"Light {text}"
    # A pulse switches the light, so only send one if it has to change.
    await pulse_node("garage", name, "light")
    return f"Light switched {text}"
