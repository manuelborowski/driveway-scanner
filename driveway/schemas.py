"""Request schemas for the HTTP API."""

import re
from ipaddress import IPv4Address
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, StringConstraints
from pydantic_core import PydanticCustomError


class NodeSettings(BaseModel):
    scanner_id: str | None = Field(default=None, min_length=1, max_length=80)
    beacon_callback_url: str | None = None
    heartbeat_callback_url: str | None = None
    adopted: bool | None = None


def _check_garage_url(url: str) -> str:
    if url and not re.fullmatch(r"http://[A-Za-z0-9.-]+(:\d{1,5})?([/?][!-~]*)?", url) or "#" in url or "\\" in url:
        raise PydanticCustomError("garage_url", "Use an http:// URL without spaces, login details or #")
    return url


# The garage firmware accepts plain HTTP URLs of up to 255 bytes. An empty URL ends the subscription.
GarageCallbackUrl = Annotated[str, StringConstraints(strip_whitespace=True, max_length=255), AfterValidator(_check_garage_url)]


class GarageNodeSettings(BaseModel):
    port_callback_url: GarageCallbackUrl | None = None
    light_callback_url: GarageCallbackUrl | None = None
    heartbeat_callback_url: GarageCallbackUrl | None = None
    logging_callback_url: GarageCallbackUrl | None = None
    adopted: bool | None = None


class GarageStatus(BaseModel):
    """The part of a garage node's status snapshot that this server uses."""

    topic: str = Field(max_length=16)
    hostname: str = Field(min_length=1, max_length=32)
    ip: IPv4Address
    version: str = Field(max_length=16)
    mode: str = Field(max_length=16)
    uptime_s: int = Field(ge=0)
    port: Literal["open", "closed", "transit", "conflict"]
    out_relais_light: bool


class Beacon(BaseModel):
    mac_address: str
    min_rssi: int = Field(ge=-127, le=0)


class BeaconObservation(BaseModel):
    scanner_id: str = Field(min_length=1, max_length=80)
    beacon_mac: str
    rssi: int = Field(ge=-127, le=20)
    uptime_ms: int = Field(ge=0)


class Heartbeat(BaseModel):
    scanner_id: str = Field(min_length=1, max_length=80)
    uptime_seconds: int = Field(ge=0)
    ble_scan_status: str = Field(max_length=40)
