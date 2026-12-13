"""Root GraphQL schema.

System fields are public; document operations require a bearer access token.
Resolvers are intentionally thin and delegate to the same services as REST.
"""

from __future__ import annotations

import logging
import uuid
from typing import Annotated, Any

import strawberry
from strawberry.types import Info

from app.core.config import get_settings
from app.core.database import check_database
from app.core.exceptions import AppError, BadRequestError, NotFoundError
from app.graphql.context import GraphQLContext
from app.graphql.types import (
    CollectionConnection,
    CollectionType,
    ConversationConnection,
    ConversationDetailType,
    ConversationType,
    DocumentConnection,
    DocumentStatusType,
    DocumentType,
    SearchConnection,
    SearchHitType,
    ToolResultType,
)
from app.models.document import DocumentStatus
from app.models.user import User
from app.services import collections as collection_service
from app.services import conversations as conversation_service
from app.services import documents as document_service
from app.services import search as search_service
from app.services import tools as tool_service
from app.services.tools import ToolName
from graphql import GraphQLError

logger = logging.getLogger("app.graphql")


@strawberry.type
class ServiceInfo:
    name: str
    version: str
    environment: str
    api_style: str


@strawberry.type
class DependencyHealth:
    name: str
    healthy: bool
    latency_ms: float | None = None


@strawberry.type
class SystemHealth:
    status: str
    version: str
    checks: list[DependencyHealth]


def _require_user(info: Info[GraphQLContext, Any]) -> User:
    user = info.context.get("user")
    if user is None:
        raise GraphQLError(
            "Authentication is required.",
            extensions={"code": "unauthorized"},
        )
    return user


def _parse_document_id(value: strawberry.ID) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except ValueError as exc:
        raise GraphQLError(
            "Document id is invalid.",
            extensions={"code": "bad_request"},
        ) from exc


def _parse_conversation_id(value: strawberry.ID) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except ValueError as exc:
        raise GraphQLError(
            "Conversation id is invalid.",
            extensions={"code": "bad_request"},
        ) from exc


def _parse_collection_id(value: strawberry.ID) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except ValueError as exc:
        raise GraphQLError(
            "Collection id is invalid.",
            extensions={"code": "bad_request"},
        ) from exc


def _not_found(exc: NotFoundError) -> GraphQLError:
    return GraphQLError(exc.message, extensions={"code": exc.code})


def _parse_document_ids(values: list[strawberry.ID] | None) -> list[uuid.UUID] | None:
    if values is None:
        return None
    try:
        return [uuid.UUID(str(value)) for value in values]
    except ValueError as exc:
        raise GraphQLError(
            "A document id is invalid.",
            extensions={"code": "bad_request"},
        ) from exc


@strawberry.input(description="Hybrid search query and optional document scope.")
class SearchInput:
    query: str
    document_ids: list[strawberry.ID] | None = None
    page: int = 1
    page_size: int = 10


@strawberry.input(description="Documents and size for a grounded AI tool.")
class ToolInput:
    document_ids: list[strawberry.ID]
    max_items: int = 5


async def _run_tool(
    info: Info[GraphQLContext, Any],
    tool: ToolName,
    tool_input: ToolInput,
) -> ToolResultType:
    user = _require_user(info)
    try:
        result = await tool_service.run_tool(
            info.context["db"],
            owner_id=user.id,
            tool=tool,
            document_ids=_parse_document_ids(tool_input.document_ids) or [],
            max_items=tool_input.max_items,
        )
    except AppError as exc:
        raise GraphQLError(exc.message, extensions={"code": exc.code}) from exc
    return ToolResultType.from_model(result)


@strawberry.type
class Query:
    @strawberry.field(description="Service name, version and environment.")
    def service_info(self) -> ServiceInfo:
        settings = get_settings()
        return ServiceInfo(
            name=settings.app_name,
            version=settings.app_version,
            environment=settings.environment,
            api_style="graphql+rest",
        )

    @strawberry.field(description="Readiness of backing services (database).")
    async def health(self) -> SystemHealth:
        settings = get_settings()
        checks: list[DependencyHealth] = []

        try:
            latency_ms = await check_database()
            checks.append(
                DependencyHealth(name="database", healthy=True, latency_ms=round(latency_ms, 2))
            )
        except Exception:  # any failure means the DB is unusable
            logger.warning("GraphQL health: database unavailable", exc_info=True)
            checks.append(DependencyHealth(name="database", healthy=False))

        overall_ok = all(check.healthy for check in checks)
        return SystemHealth(
            status="ok" if overall_ok else "degraded",
            version=settings.app_version,
            checks=checks,
        )

    @strawberry.field(description="Paginated, searchable list of the caller's documents.")
    async def documents(
        self,
        info: Info[GraphQLContext, Any],
        page: int = 1,
        page_size: int = 20,
        search: str | None = None,
        status: DocumentStatusType | None = None,
    ) -> DocumentConnection:
        user = _require_user(info)
        page = max(1, page)
        page_size = min(max(1, page_size), document_service.MAX_PAGE_SIZE)
        model_status = DocumentStatus(status.value) if status is not None else None

        items, total, pages = await document_service.list_documents(
            info.context["db"],
            owner_id=user.id,
            page=page,
            page_size=page_size,
            search=search,
            status=model_status,
        )
        return DocumentConnection(
            items=[DocumentType.from_model(item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
            pages=pages,
            has_next=page < pages,
        )

    @strawberry.field(description="A single document owned by the caller.")
    async def document(
        self,
        info: Info[GraphQLContext, Any],
        document_id: strawberry.ID,
    ) -> DocumentType:
        user = _require_user(info)
        try:
            document = await document_service.get_document(
                info.context["db"],
                owner_id=user.id,
                document_id=_parse_document_id(document_id),
            )
        except AppError as exc:
            raise GraphQLError(exc.message, extensions={"code": exc.code}) from exc
        return DocumentType.from_model(document)

    @strawberry.field(
        description="Hybrid semantic + keyword search over the caller's indexed chunks."
    )
    async def search(
        self,
        info: Info[GraphQLContext, Any],
        search_input: Annotated[SearchInput, strawberry.argument(name="input")],
    ) -> SearchConnection:
        user = _require_user(info)
        try:
            result = await search_service.search_documents(
                info.context["db"],
                owner_id=user.id,
                query=search_input.query,
                document_ids=_parse_document_ids(search_input.document_ids),
                page=search_input.page,
                page_size=search_input.page_size,
            )
        except BadRequestError as exc:
            raise GraphQLError(exc.message, extensions={"code": exc.code}) from exc
        return SearchConnection(
            items=[SearchHitType.from_hit(hit) for hit in result.items],
            total=result.total,
            page=result.page,
            page_size=result.page_size,
            pages=result.pages,
            has_next=result.has_next,
        )

    @strawberry.field(description="Paginated list of the caller's conversations.")
    async def conversations(
        self,
        info: Info[GraphQLContext, Any],
        page: int = 1,
        page_size: int = 20,
    ) -> ConversationConnection:
        user = _require_user(info)
        items, total, page, page_size, has_next = await conversation_service.list_conversations(
            info.context["db"],
            owner_id=user.id,
            page=page,
            page_size=page_size,
        )
        return ConversationConnection(
            items=[ConversationType.from_model(item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
            pages=(total + page_size - 1) // page_size if total else 0,
            has_next=has_next,
        )

    @strawberry.field(description="A conversation with its message history and citations.")
    async def conversation(
        self,
        info: Info[GraphQLContext, Any],
        conversation_id: strawberry.ID,
    ) -> ConversationDetailType:
        user = _require_user(info)
        try:
            conversation = await conversation_service.get_conversation(
                info.context["db"],
                owner_id=user.id,
                conversation_id=_parse_conversation_id(conversation_id),
                with_messages=True,
            )
        except AppError as exc:
            raise GraphQLError(exc.message, extensions={"code": exc.code}) from exc
        return ConversationDetailType.from_model(conversation)

    @strawberry.field(description="Paginated, searchable list of the caller's collections.")
    async def collections(
        self,
        info: Info[GraphQLContext, Any],
        page: int = 1,
        page_size: int = 20,
        search: str | None = None,
    ) -> CollectionConnection:
        user = _require_user(info)
        items, total, page, page_size, has_next = await collection_service.list_collections(
            info.context["db"],
            owner_id=user.id,
            page=page,
            page_size=page_size,
            search=search,
        )
        return CollectionConnection(
            items=[CollectionType.from_model(item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
            pages=(total + page_size - 1) // page_size if total else 0,
            has_next=has_next,
        )


@strawberry.type
class Mutation:
    @strawberry.mutation(description="Rename a document's display name.")
    async def rename_document(
        self,
        info: Info[GraphQLContext, Any],
        document_id: strawberry.ID,
        filename: str,
    ) -> DocumentType:
        user = _require_user(info)
        try:
            document = await document_service.rename_document(
                info.context["db"],
                owner_id=user.id,
                document_id=_parse_document_id(document_id),
                filename=filename,
            )
        except NotFoundError as exc:
            raise _not_found(exc) from exc
        return DocumentType.from_model(document)

    @strawberry.mutation(description="Delete a document, its chunks and stored file.")
    async def delete_document(
        self,
        info: Info[GraphQLContext, Any],
        document_id: strawberry.ID,
    ) -> bool:
        user = _require_user(info)
        try:
            await document_service.delete_document(
                info.context["db"],
                owner_id=user.id,
                document_id=_parse_document_id(document_id),
            )
        except NotFoundError as exc:
            raise _not_found(exc) from exc
        return True

    @strawberry.mutation(description="Create a conversation with an optional document scope.")
    async def create_conversation(
        self,
        info: Info[GraphQLContext, Any],
        title: str | None = None,
        document_ids: list[strawberry.ID] | None = None,
    ) -> ConversationType:
        user = _require_user(info)
        try:
            conversation = await conversation_service.create_conversation(
                info.context["db"],
                owner_id=user.id,
                title=title,
                document_ids=_parse_document_ids(document_ids),
            )
        except AppError as exc:
            raise GraphQLError(exc.message, extensions={"code": exc.code}) from exc
        return ConversationType.from_model(conversation)

    @strawberry.mutation(description="Rename one of the caller's conversations.")
    async def rename_conversation(
        self,
        info: Info[GraphQLContext, Any],
        conversation_id: strawberry.ID,
        title: str,
    ) -> ConversationType:
        user = _require_user(info)
        try:
            conversation = await conversation_service.rename_conversation(
                info.context["db"],
                owner_id=user.id,
                conversation_id=_parse_conversation_id(conversation_id),
                title=title,
            )
        except AppError as exc:
            raise GraphQLError(exc.message, extensions={"code": exc.code}) from exc
        return ConversationType.from_model(conversation)

    @strawberry.mutation(description="Delete a conversation and its messages.")
    async def delete_conversation(
        self,
        info: Info[GraphQLContext, Any],
        conversation_id: strawberry.ID,
    ) -> bool:
        user = _require_user(info)
        try:
            await conversation_service.delete_conversation(
                info.context["db"],
                owner_id=user.id,
                conversation_id=_parse_conversation_id(conversation_id),
            )
        except AppError as exc:
            raise GraphQLError(exc.message, extensions={"code": exc.code}) from exc
        return True

    @strawberry.mutation(description="Create a collection with optional documents.")
    async def create_collection(
        self,
        info: Info[GraphQLContext, Any],
        name: str,
        description: str | None = None,
        document_ids: list[strawberry.ID] | None = None,
    ) -> CollectionType:
        user = _require_user(info)
        try:
            collection = await collection_service.create_collection(
                info.context["db"],
                owner_id=user.id,
                name=name,
                description=description,
                document_ids=_parse_document_ids(document_ids),
            )
        except AppError as exc:
            raise GraphQLError(exc.message, extensions={"code": exc.code}) from exc
        return CollectionType.from_model(collection)

    @strawberry.mutation(description="Update a collection's metadata or document scope.")
    async def update_collection(
        self,
        info: Info[GraphQLContext, Any],
        collection_id: strawberry.ID,
        name: str | None = None,
        description: str | None = None,
        document_ids: list[strawberry.ID] | None = None,
    ) -> CollectionType:
        user = _require_user(info)
        try:
            collection = await collection_service.update_collection(
                info.context["db"],
                owner_id=user.id,
                collection_id=_parse_collection_id(collection_id),
                name=name,
                description=description,
                document_ids=_parse_document_ids(document_ids),
            )
        except AppError as exc:
            raise GraphQLError(exc.message, extensions={"code": exc.code}) from exc
        return CollectionType.from_model(collection)

    @strawberry.mutation(description="Delete a collection without deleting its documents.")
    async def delete_collection(
        self,
        info: Info[GraphQLContext, Any],
        collection_id: strawberry.ID,
    ) -> bool:
        user = _require_user(info)
        try:
            await collection_service.delete_collection(
                info.context["db"],
                owner_id=user.id,
                collection_id=_parse_collection_id(collection_id),
            )
        except AppError as exc:
            raise GraphQLError(exc.message, extensions={"code": exc.code}) from exc
        return True

    @strawberry.mutation(description="Generate a grounded summary of selected documents.")
    async def summarize(
        self,
        info: Info[GraphQLContext, Any],
        tool_input: Annotated[ToolInput, strawberry.argument(name="input")],
    ) -> ToolResultType:
        return await _run_tool(info, "summary", tool_input)

    @strawberry.mutation(description="Compare two or more indexed documents.")
    async def compare_documents(
        self,
        info: Info[GraphQLContext, Any],
        tool_input: Annotated[ToolInput, strawberry.argument(name="input")],
    ) -> ToolResultType:
        return await _run_tool(info, "compare", tool_input)

    @strawberry.mutation(description="Extract grounded key information from documents.")
    async def extract_key_information(
        self,
        info: Info[GraphQLContext, Any],
        tool_input: Annotated[ToolInput, strawberry.argument(name="input")],
    ) -> ToolResultType:
        return await _run_tool(info, "extract", tool_input)

    @strawberry.mutation(description="Generate study flashcards from selected documents.")
    async def generate_flashcards(
        self,
        info: Info[GraphQLContext, Any],
        tool_input: Annotated[ToolInput, strawberry.argument(name="input")],
    ) -> ToolResultType:
        return await _run_tool(info, "flashcards", tool_input)

    @strawberry.mutation(description="Generate a grounded multiple-choice quiz.")
    async def generate_quiz(
        self,
        info: Info[GraphQLContext, Any],
        tool_input: Annotated[ToolInput, strawberry.argument(name="input")],
    ) -> ToolResultType:
        return await _run_tool(info, "quiz", tool_input)


schema = strawberry.Schema(query=Query, mutation=Mutation)
