"""FastAPI application setup and page routes."""

import asyncio
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from driveway.access import PublicKeyMiddleware
from driveway.adoption import adoption_listener
from driveway.api import manage_beacons, manage_nodes, node_callbacks
from driveway.config import PUBLIC_KEY, STATIC_DIR
from driveway.database import init_db
from driveway.version import get_version


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    stop_listener = threading.Event()
    listener = asyncio.create_task(asyncio.to_thread(adoption_listener, stop_listener))
    yield
    stop_listener.set()
    await listener


app = FastAPI(title="Driveway Scanner", lifespan=lifespan)
app.add_middleware(PublicKeyMiddleware, key=PUBLIC_KEY)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.include_router(manage_nodes.router)
app.include_router(manage_beacons.router)
app.include_router(node_callbacks.router)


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
