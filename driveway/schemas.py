"""Request schemas for the HTTP API."""

from pydantic import BaseModel, Field


class NodeSettings(BaseModel):
    scanner_id: str | None = Field(default=None, min_length=1, max_length=80)
    beacon_callback_url: str | None = None
    heartbeat_callback_url: str | None = None
    adopted: bool | None = None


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
