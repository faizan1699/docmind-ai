"""Shared FastAPI dependencies.

Repositories/services are added here as phases land; keeping a single module
prevents route modules from importing concrete infrastructure directly.
"""

from app.core.database import get_db

__all__ = ["get_db"]
