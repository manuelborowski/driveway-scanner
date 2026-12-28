"""HTTP endpoints for the calibrate page."""

from typing import Any

from fastapi import APIRouter

from driveway.calibration import change_session, poll_calibration, record_mark
from driveway.schemas import CalibrationMark, CalibrationSession

router = APIRouter(prefix="/api/calibration", tags=["calibration"])


@router.post("/poll")
def poll() -> dict[str, Any]:
    """Current run and latest beacons. This also keeps the recording going."""
    return poll_calibration()


@router.post("/session")
def set_session(session: CalibrationSession) -> dict[str, bool]:
    change_session(session)
    return {"ok": True}


@router.post("/marks")
def add_mark(mark: CalibrationMark) -> dict[str, bool]:
    record_mark(mark)
    return {"ok": True}
