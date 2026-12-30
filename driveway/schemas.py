"""Schemas for requests from the pages and messages from the nodes."""

import re
from ipaddress import IPv4Address
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints
from pydantic_core import PydanticCustomError


def _check_url(url: str) -> str:
    if url and not re.fullmatch(r"http://[A-Za-z0-9.-]+(:\d{1,5})?([/?][!-~]*)?", url) or "#" in url or "\\" in url:
        raise PydanticCustomError("callback_url", "Use an http:// URL without spaces, login details or #")
    return url


# Nodes accept plain HTTP URLs of up to 255 bytes. An empty URL ends the subscription.
CallbackUrl = Annotated[str, StringConstraints(strip_whitespace=True, max_length=255), AfterValidator(_check_url)]
NodeType = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,19}$")]
NodeName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class NodeSettings(BaseModel):
    name: NodeName | None = None
    callbacks: dict[str, CallbackUrl] | None = None
    adopted: bool | None = None


class NodeAddress(BaseModel):
    ip_address: IPv4Address
    api_port: int = Field(default=80, ge=1, le=65535)


class NodeIdentity(BaseModel):
    node: NodeType
    name: NodeName


class Announcement(NodeIdentity):
    ip_address: IPv4Address
    api_port: int = Field(ge=1, le=65535)
    firmware_version: str = Field(max_length=32)


class NodeStatus(Announcement):
    """A heartbeat or another callback with the node's status. Fields of one node type are kept as extra fields."""

    model_config = ConfigDict(extra="allow")

    topic: str = Field(max_length=20)
    uptime_seconds: int = Field(ge=0)


class NodeLog(BaseModel):
    """One message from the log of a node."""

    node: NodeType
    name: NodeName
    uptime_ms: int = Field(ge=0)
    message: str = Field(max_length=500)
    # Earlier messages that the node could not deliver.
    dropped: int = Field(default=0, ge=0)


class Beacon(BaseModel):
    mac_address: str
    type: Literal["Eye Beacon", "BCN02"]
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] = ""
    min_rssi: int = Field(ge=-127, le=0)


class BeaconObservation(BaseModel):
    name: NodeName
    beacon_mac: str
    rssi: int = Field(ge=-127, le=20)
    uptime_ms: int = Field(ge=0)


class CalibrationAction(BaseModel):
    """A button pushed on the calibrate page."""

    # Time since the push. The page can be offline for a while, and its clock can differ.
    age_ms: int = Field(ge=0, le=30 * 24 * 3600 * 1000)


class CalibrationRecording(CalibrationAction):
    recording: bool


class CalibrationSession(CalibrationAction):
    """The run and direction selected on the calibrate page."""

    run: int = Field(ge=1, le=9999)
    direction: Literal["leaving", "returning"]


class CalibrationMark(CalibrationSession):
    """A pushed button: the car is in an area, or crosses from one to the next."""

    id: str = Field(min_length=1, max_length=40)
    position: Literal["A", "B", "C", "D", "E", "A-B", "B-C", "C-D", "D-E"]


class GarageControl(BaseModel):
    enabled: bool
