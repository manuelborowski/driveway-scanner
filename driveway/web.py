"""FastAPI application setup and page routes."""

import asyncio
import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from driveway.access import PublicKeyMiddleware
from driveway.adoption import adoption_listener
from driveway.api import calibration, garage_control, manage_beacons, manage_nodes, node_callbacks
from driveway.config import PUBLIC_KEY, STATIC_DIR
from driveway.database import init_db
from driveway.log import setup_logging
from driveway.version import get_version

logger = logging.getLogger("driveway.web")
setup_logging()


@asynccontextmanager
async def lifespan(_: FastAPI):
    logger.info("Starting version %s", get_version())
    init_db()
    stop_listener = threading.Event()
    listener = asyncio.create_task(asyncio.to_thread(adoption_listener, stop_listener))
    yield
    stop_listener.set()
    await listener
    logger.info("Stopped")


app = FastAPI(title="Driveway Scanner", lifespan=lifespan)
app.add_middleware(PublicKeyMiddleware, key=PUBLIC_KEY)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.include_router(manage_nodes.router)
app.include_router(manage_beacons.router)
app.include_router(node_callbacks.router)
app.include_router(calibration.router)
app.include_router(garage_control.router)


@app.get("/api/version")
def version() -> dict[str, str]:
    return {"version": get_version()}


@app.get("/")
def home() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/received")
def received_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "received.html")


@app.get("/mobile")
def mobile_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "mobile.html")


@app.get("/calibrate")
def calibrate_page() -> FileResponse:
    return FileResponse(STATIC_DIR / "calibrate.html")
