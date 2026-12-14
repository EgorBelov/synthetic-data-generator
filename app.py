"""ASGI entry point for uvicorn app:app."""

from src.api.routes import app

__all__ = ["app"]
