"""HTTP endpoints for the events of the tags and the automatic garage control."""

from typing import Any

from fastapi import APIRouter

from driveway.presence import enable_garage_control, presence_overview
from driveway.schemas import GarageControl

router = APIRouter(prefix="/api/garage-control", tags=["garage control"])


@router.get("")
def get_overview() -> dict[str, Any]:
    return presence_overview()


@router.put("")
def set_garage_control(control: GarageControl) -> dict[str, bool]:
    enable_garage_control(control.enabled)
    return {"ok": True}
