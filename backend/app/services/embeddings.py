"""Embedding providers for chunk indexing and query retrieval.

The provider is selected through settings. ``deterministic`` is a
dependency-free hashing embedder for local development and tests; it captures
lexical overlap but not semantics. Production should use ``openai`` or
``sentence_transformers``.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import re
from collections.abc import Sequence
from itertools import pairwise
from typing import Any, Protocol

import httpx

from app.core.config import get_settings

logger = logging.getLogger("app.embeddings")

_TOKEN_RE = re.compile(r"[a-z0-9]+")


class EmbeddingError(Exception):
    """Embedding generation failed; callers expose a safe failure to users."""

    def __init__(self, message: str = "Embedding generation failed.") -> None:
        super().__init__(message)


class EmbeddingProvider(Protocol):
    """Minimal contract shared by all embedding backends."""

    @property
    def dimensions(self) -> int: ...

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    async def embed_query(self, text: str) -> list[float]: ...


def _normalise(vector: list[float]) -> list[float]:
    """Return an L2-normalised copy so cosine similarity is well-behaved."""
    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0.0:
        vector[0] = 1.0
        return vector
    return [value / norm for value in vector]


class DeterministicEmbeddingProvider:
    """Hashing embedder using word unigrams and bigrams.

    Deterministic across processes and machines, which keeps tests stable and
    makes local development possible without an API key. It is deliberately
    lexical: the same words produce similar vectors, unrelated words do not.
    """

    def __init__(self, dimensions: int) -> None:
        if dimensions <= 0:
            raise ValueError("Embedding dimensions must be positive.")
        self._dimensions = dimensions

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def _embed(self, text: str) -> list[float]:
        tokens = _TOKEN_RE.findall(text.lower())
        bigrams = [f"{left}:{right}" for left, right in pairwise(tokens)]
        features = [*tokens, *bigrams]
        if not features:
            features = [text.strip().lower() or "empty"]

        vector = [0.0] * self._dimensions
        for feature in features:
            digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
            index = int.from_bytes(digest[:4], "little") % self._dimensions
            vector[index] += 1.0 if digest[4] & 1 else -1.0
        return _normalise(vector)

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return await asyncio.to_thread(lambda: [self._embed(text) for text in texts])

    async def embed_query(self, text: str) -> list[float]:
        return await asyncio.to_thread(self._embed, text)


class OpenAIEmbeddingProvider:
    """OpenAI embeddings over plain HTTP.

    The SDK is intentionally not used: the API is small, and keeping the
    dependency surface tight makes container builds predictable.
    """

    def __init__(
        self,
        *,
        model: str,
        dimensions: int,
        base_url: str | None,
        timeout_seconds: int,
    ) -> None:
        self._model = model
        self._dimensions = dimensions
        self._base_url = (base_url or "https://api.openai.com/v1").rstrip("/")
        self._timeout_seconds = timeout_seconds

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def _payload(self, texts: Sequence[str]) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self._model,
            "input": list(texts),
            "encoding_format": "float",
        }
        # Only the v3 family accepts a dimensions parameter.
        if self._model.startswith("text-embedding-3"):
            payload["dimensions"] = self._dimensions
        return payload

    async def _request(self, texts: Sequence[str]) -> list[list[float]]:
        settings = get_settings()
        api_key = settings.openai_api_key
        if api_key is None:
            raise EmbeddingError("Embedding provider is not configured.")

        headers = {"Authorization": f"Bearer {api_key.get_secret_value()}"}
        try:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                response = await client.post(
                    f"{self._base_url}/embeddings",
                    headers=headers,
                    json=self._payload(texts),
                )
                response.raise_for_status()
                payload = response.json()
        except httpx.HTTPStatusError as exc:
            logger.warning(
                "Embedding provider rejected request with status %s",
                exc.response.status_code,
            )
            raise EmbeddingError("Embedding provider rejected the request.") from exc
        except httpx.RequestError as exc:
            logger.warning("Embedding provider request failed: %s", type(exc).__name__)
            raise EmbeddingError("Embedding provider is unavailable.") from exc
        except ValueError as exc:
            raise EmbeddingError("Embedding provider returned invalid JSON.") from exc

        entries = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(entries, list) or len(entries) != len(texts):
            raise EmbeddingError("Embedding provider returned an unexpected response.")

        ordered = sorted(entries, key=lambda entry: int(entry.get("index", 0)))
        vectors: list[list[float]] = []
        for entry in ordered:
            embedding = entry.get("embedding") if isinstance(entry, dict) else None
            if not isinstance(embedding, list):
                raise EmbeddingError("Embedding provider returned an unexpected response.")
            vectors.append([float(value) for value in embedding])
        return vectors

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return await self._request(texts)

    async def embed_query(self, text: str) -> list[float]:
        vectors = await self._request([text])
        return vectors[0]


class SentenceTransformerEmbeddingProvider:
    """Optional local sentence-transformers backend.

    Imported lazily so the base image does not need torch unless this backend
    is selected explicitly.
    """

    def __init__(self, *, model: str, dimensions: int) -> None:
        self._model_name = model
        self._dimensions = dimensions
        self._model: Any = None

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def _encode(self, texts: Sequence[str]) -> list[list[float]]:
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as exc:  # pragma: no cover - optional extra
                raise EmbeddingError("sentence-transformers is not installed.") from exc
            self._model = SentenceTransformer(self._model_name)
        vectors = self._model.encode(list(texts), normalize_embeddings=True)
        return [[float(value) for value in vector] for vector in vectors]

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return await asyncio.to_thread(self._encode, list(texts))

    async def embed_query(self, text: str) -> list[float]:
        vectors = await asyncio.to_thread(self._encode, [text])
        return vectors[0]


_PROVIDER_CACHE: dict[tuple[str, str, int, str | None, int], EmbeddingProvider] = {}


def _build_provider(
    provider: str,
    *,
    model: str,
    dimensions: int,
    base_url: str | None,
    timeout_seconds: int,
) -> EmbeddingProvider:
    if provider == "deterministic":
        return DeterministicEmbeddingProvider(dimensions)
    if provider == "openai":
        return OpenAIEmbeddingProvider(
            model=model,
            dimensions=dimensions,
            base_url=base_url,
            timeout_seconds=timeout_seconds,
        )
    if provider == "sentence_transformers":
        return SentenceTransformerEmbeddingProvider(model=model, dimensions=dimensions)
    raise EmbeddingError("Unsupported embedding provider.")


def get_embedding_provider() -> EmbeddingProvider:
    """Return a cached provider for the current settings."""
    settings = get_settings()
    key = (
        settings.embedding_provider,
        settings.embedding_model,
        settings.embedding_dimensions,
        settings.openai_base_url,
        settings.embedding_timeout_seconds,
    )
    provider = _PROVIDER_CACHE.get(key)
    if provider is None:
        provider = _build_provider(
            settings.embedding_provider,
            model=settings.embedding_model,
            dimensions=settings.embedding_dimensions,
            base_url=settings.openai_base_url,
            timeout_seconds=settings.embedding_timeout_seconds,
        )
        _PROVIDER_CACHE[key] = provider
    return provider


def reset_embedding_provider_cache() -> None:
    """Drop cached providers (used by tests that change settings)."""
    _PROVIDER_CACHE.clear()


async def embed_texts(texts: Sequence[str]) -> list[list[float]]:
    """Embed a sequence in configured batches, validating the response shape."""
    if not texts:
        return []

    settings = get_settings()
    provider = get_embedding_provider()
    batch_size = max(1, settings.embedding_batch_size)
    vectors: list[list[float]] = []

    for start in range(0, len(texts), batch_size):
        batch = texts[start : start + batch_size]
        batch_vectors = await provider.embed_documents(batch)
        if len(batch_vectors) != len(batch):
            raise EmbeddingError("Embedding provider returned the wrong number of vectors.")
        vectors.extend(batch_vectors)

    for vector in vectors:
        if len(vector) != provider.dimensions:
            raise EmbeddingError("Embedding provider returned vectors with the wrong size.")
    return vectors


async def embed_query(text: str) -> list[float]:
    """Embed one search query and validate its dimensions."""
    if not text.strip():
        raise EmbeddingError("The search query must not be empty.")
    provider = get_embedding_provider()
    vector = await provider.embed_query(text)
    if len(vector) != provider.dimensions:
        raise EmbeddingError("Embedding provider returned a vector with the wrong size.")
    return vector
