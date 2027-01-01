"""HTTP endpoints for the calibrate page."""

from typing import Any

from fastapi import APIRouter

from driveway.calibration import calibration_state, change_recording, record_mark
from driveway.schemas import CalibrationMark, CalibrationRecording

router = APIRouter(prefix="/api/calibration", tags=["calibration"])


@router.get("")
def get_calibration() -> dict[str, Any]:
    return calibration_state()


@router.post("/recording")
def set_recording(recording: CalibrationRecording) -> dict[str, bool]:
    change_recording(recording)
    return {"ok": True}


@router.post("/marks")
def add_mark(mark: CalibrationMark) -> dict[str, bool]:
    record_mark(mark)
    return {"ok": True}
