"""Version 1 API router.

Feature routers are registered here as they are implemented, keeping
``app.main`` free of endpoint knowledge.
"""

from fastapi import APIRouter

from app.api.v1 import auth, chat, documents, health

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(documents.router)
api_router.include_router(chat.router)
