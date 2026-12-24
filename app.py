"""Uvicorn entry point; application modules live in the driveway package."""

from driveway.web import app

__all__ = ["app"]
