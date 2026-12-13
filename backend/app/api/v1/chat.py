"""REST chat endpoint: server-sent events are a poor fit for GraphQL.

Conversation CRUD and history live in GraphQL. This module owns the streaming
boundary only: authenticate, confirm ownership, then stream grounded deltas.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, chat_rate_limit
from app.core.database import get_db
from app.schemas.chat import ChatMessageCreate
from app.services.chat import stream_chat_response
from app.services.conversations import get_conversation

router = APIRouter(prefix="/chat", tags=["chat"])


@router.post(
    "/conversations/{conversation_id}/messages",
    summary="Ask a grounded question and stream the answer",
    responses={
        404: {"description": "Conversation not found."},
        429: {"description": "Too many chat requests."},
    },
)
async def send_message(
    conversation_id: uuid.UUID,
    payload: ChatMessageCreate,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[None, Depends(chat_rate_limit)],
) -> StreamingResponse:
    # Fail with a normal 404 before the response starts streaming.
    await get_conversation(
        db,
        owner_id=current_user.id,
        conversation_id=conversation_id,
        with_messages=False,
    )
    return StreamingResponse(
        stream_chat_response(
            db,
            owner_id=current_user.id,
            conversation_id=conversation_id,
            question=payload.content,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
