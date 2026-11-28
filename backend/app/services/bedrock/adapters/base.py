"""Base adapter interfaces, DTOs, and domain exceptions for Bedrock models."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Iterator


class CapabilityError(ValueError):
    """Raised when a model lacks a required capability or is disabled/unsupported."""


class BedrockInvocationError(RuntimeError):
    """Raised when an AWS Bedrock runtime invocation fails."""

    def __init__(self, message: str, *, code: str = "BedrockError", status_code: int = 502):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


@dataclass(frozen=True)
class ModelRecord:
    """Normalized model capability metadata stored in PostgreSQL and used for routing."""

    model_id: str
    foundation_model_id: str | None
    provider_name: str
    display_name: str
    inference_mode: str
    target_invoke_id: str
    inference_profile_arn: str | None
    input_modalities: tuple[str, ...]
    output_modalities: tuple[str, ...]
    supported_inference_types: tuple[str, ...]
    supports_streaming: bool
    supports_vision: bool
    supports_embedding: bool
    supports_chat: bool
    uses_converse_api: bool
    availability_status: str
    availability_reason: str | None
    is_enabled: bool
    pricing_meta: dict[str, Any] | None = None


@dataclass(frozen=True)
class ChatImageAttachment:
    """Raw image attachment passed to vision-capable Bedrock models."""

    filename: str
    image_format: str  # "png" | "jpeg" | "gif" | "webp"
    data: bytes


@dataclass(frozen=True)
class ChatMessageInput:
    """Single conversation turn supplied to a chat adapter."""

    role: str  # "user" | "assistant"
    text: str
    images: tuple[ChatImageAttachment, ...] = ()


@dataclass(frozen=True)
class ChatRequest:
    """Normalized inference request passed to model adapters."""

    model: ModelRecord
    messages: tuple[ChatMessageInput, ...]
    system_prompt: str | None = None
    max_tokens: int = 2048
    temperature: float = 0.5


@dataclass(frozen=True)
class StreamEvent:
    """Normalized SSE event emitted during streaming inference."""

    event_type: str  # "delta" | "reasoning" | "metadata"
    text: str = ""
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    stop_reason: str | None = None
    latency_ms: int | None = None


@dataclass(frozen=True)
class ChatCompletionResult:
    """Normalized non-streaming chat completion response."""

    text: str
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    stop_reason: str | None
    latency_ms: int


@dataclass(frozen=True)
class EmbeddingResult:
    """Normalized vector embedding output."""

    vector: list[float]
    input_tokens: int | None
    model_id: str
    dimensions: int = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "dimensions", len(self.vector))


class BaseModelAdapter(ABC):
    """Abstract interface implemented by Bedrock chat/inference adapters."""

    @abstractmethod
    def chat(self, request: ChatRequest) -> ChatCompletionResult:
        """Execute a synchronous non-streaming chat request."""

    @abstractmethod
    def chat_stream(self, request: ChatRequest) -> Iterator[StreamEvent]:
        """Execute a streaming chat request yielding normalized StreamEvent items."""
