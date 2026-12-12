"""Import all ORM models so metadata is complete for Alembic and tests."""

from app.models.base import Base
from app.models.collection import Collection, collection_documents
from app.models.conversation import Conversation, conversation_documents
from app.models.document import Document, DocumentChunk, DocumentStatus
from app.models.message import Message, MessageRole
from app.models.user import (
    AuthToken,
    AuthTokenPurpose,
    RefreshToken,
    User,
    UserRole,
)

__all__ = [
    "AuthToken",
    "AuthTokenPurpose",
    "Base",
    "Collection",
    "Conversation",
    "Document",
    "DocumentChunk",
    "DocumentStatus",
    "Message",
    "MessageRole",
    "RefreshToken",
    "User",
    "UserRole",
    "collection_documents",
    "conversation_documents",
]
