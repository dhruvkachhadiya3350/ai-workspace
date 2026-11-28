"""Amazon Bedrock embedding adapter for RAG vector generation."""

from __future__ import annotations

import json
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from app.config.settings import get_settings
from app.services.bedrock.adapters.base import (
    BedrockInvocationError,
    CapabilityError,
    EmbeddingResult,
)
from app.services.bedrock.adapters.converse_adapter import _translate_client_error
from app.services.bedrock.client import BOTO_CONFIG, create_boto_session


class EmbeddingAdapter:
    """Generates embeddings using compatible Amazon Bedrock embedding models."""

    def __init__(self, model_id: str | None = None, expected_dimension: int | None = None):
        settings = get_settings()
        self.model_id = model_id or settings.bedrock_embedding_model_id
        self.expected_dimension = expected_dimension or settings.embedding_dimension

    def embed_text(
        self, text: str, *, input_type: str = "search_document"
    ) -> EmbeddingResult:
        """Embed a single string and validate dimension against pgvector schema."""
        cleaned = text.strip()
        if not cleaned:
            raise ValueError("Cannot embed empty text.")

        session = create_boto_session()
        runtime = session.client("bedrock-runtime", config=BOTO_CONFIG)
        lower_id = self.model_id.lower()

        if "titan-embed-text-v2" in lower_id:
            payload: dict[str, Any] = {
                "inputText": cleaned,
                "dimensions": self.expected_dimension,
                "normalize": True,
            }
        elif "titan-embed" in lower_id:
            payload = {"inputText": cleaned}
        elif "cohere.embed" in lower_id:
            payload = {
                "texts": [cleaned],
                "input_type": input_type,
                "truncate": "END",
            }
        else:
            payload = {"inputText": cleaned}

        try:
            response = runtime.invoke_model(
                modelId=self.model_id,
                contentType="application/json",
                accept="application/json",
                body=json.dumps(payload),
            )
        except ClientError as exc:
            raise _translate_client_error(exc) from exc
        except BotoCoreError as exc:
            raise BedrockInvocationError(str(exc), code=type(exc).__name__) from exc

        body = json.loads(response["body"].read().decode("utf-8"))
        vector: list[float] | None = None
        input_tokens: int | None = body.get("inputTextTokenCount")

        if isinstance(body.get("embedding"), list):
            vector = [float(v) for v in body["embedding"]]
        elif isinstance(body.get("embeddings"), list) and body["embeddings"]:
            first = body["embeddings"][0]
            if isinstance(first, list):
                vector = [float(v) for v in first]
        elif (
            isinstance(body.get("embeddings"), dict)
            and isinstance(body["embeddings"].get("float"), list)
            and body["embeddings"]["float"]
        ):
            vector = [float(v) for v in body["embeddings"]["float"][0]]

        if not vector:
            raise BedrockInvocationError(
                f"Embedding model {self.model_id} returned no embedding vector.",
                code="InvalidEmbeddingResponse",
            )

        if len(vector) != self.expected_dimension:
            raise CapabilityError(
                f"Embedding dimension mismatch: expected {self.expected_dimension}, "
                f"got {len(vector)} from {self.model_id}."
            )

        return EmbeddingResult(
            vector=vector,
            input_tokens=input_tokens,
            model_id=self.model_id,
        )
