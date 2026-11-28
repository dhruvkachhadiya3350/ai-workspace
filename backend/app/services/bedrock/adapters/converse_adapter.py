"""Amazon Bedrock Converse & ConverseStream adapter."""

from __future__ import annotations

import time
from typing import Any, Iterator

from botocore.exceptions import BotoCoreError, ClientError

from app.services.bedrock.adapters.base import (
    BaseModelAdapter,
    BedrockInvocationError,
    CapabilityError,
    ChatCompletionResult,
    ChatMessageInput,
    ChatRequest,
    StreamEvent,
)
from app.services.bedrock.client import BOTO_CONFIG, create_boto_session

BEDROCK_IMAGE_FORMAT_MAP = {
    "jpg": "jpeg",
    "jpeg": "jpeg",
    "png": "png",
    "gif": "gif",
    "webp": "webp",
}


def _translate_client_error(exc: ClientError) -> BedrockInvocationError:
    err = exc.response.get("Error", {})
    code = err.get("Code", "ClientError")
    message = err.get("Message", str(exc))
    if code == "AccessDeniedException":
        return BedrockInvocationError(message, code=code, status_code=403)
    if code == "ResourceNotFoundException":
        return BedrockInvocationError(message, code=code, status_code=404)
    if code == "ThrottlingException":
        return BedrockInvocationError(message, code=code, status_code=429)
    if code == "ValidationException":
        return BedrockInvocationError(message, code=code, status_code=400)
    return BedrockInvocationError(message, code=code, status_code=502)


def _normalize_converse_messages(
    messages: tuple[ChatMessageInput, ...], *, supports_vision: bool
) -> list[dict[str, Any]]:
    """Build valid alternating Converse messages (must start with 'user')."""
    normalized: list[dict[str, Any]] = []

    for msg in messages:
        if msg.role not in {"user", "assistant"}:
            continue
        if msg.images and not supports_vision:
            raise CapabilityError(
                "The selected model does not support image inputs. "
                "Switch to a vision-capable model or enable Textract OCR."
            )

        blocks: list[dict[str, Any]] = []
        if msg.text.strip():
            blocks.append({"text": msg.text})
        for img in msg.images:
            fmt = BEDROCK_IMAGE_FORMAT_MAP.get(img.image_format.lower())
            if not fmt:
                raise CapabilityError(
                    f"Unsupported image format for Bedrock Converse: {img.image_format}"
                )
            blocks.append(
                {
                    "image": {
                        "format": fmt,
                        "source": {"bytes": img.data},
                    }
                }
            )
        if not blocks:
            blocks.append({"text": " "})

        if normalized and normalized[-1]["role"] == msg.role:
            # Merge consecutive turns of the same role required by providers like Anthropic/Mistral
            normalized[-1]["content"].extend(blocks)
        else:
            normalized.append({"role": msg.role, "content": blocks})

    while normalized and normalized[0]["role"] != "user":
        normalized.pop(0)

    if not normalized:
        raise CapabilityError("At least one user message is required.")

    return normalized


class ConverseAdapter(BaseModelAdapter):
    """Unified adapter using AWS Bedrock Converse and ConverseStream APIs."""

    def _build_kwargs(self, request: ChatRequest) -> dict[str, Any]:
        converse_messages = _normalize_converse_messages(
            request.messages, supports_vision=request.model.supports_vision
        )
        kwargs: dict[str, Any] = {
            "modelId": request.model.target_invoke_id,
            "messages": converse_messages,
            "inferenceConfig": {
                "maxTokens": request.max_tokens,
                "temperature": request.temperature,
            },
        }
        if request.system_prompt and request.system_prompt.strip():
            kwargs["system"] = [{"text": request.system_prompt.strip()}]
        return kwargs

    def chat(self, request: ChatRequest) -> ChatCompletionResult:
        kwargs = self._build_kwargs(request)
        session = create_boto_session()
        runtime = session.client("bedrock-runtime", config=BOTO_CONFIG)

        start = time.perf_counter()
        try:
            response = runtime.converse(**kwargs)
        except ClientError as exc:
            raise _translate_client_error(exc) from exc
        except BotoCoreError as exc:
            raise BedrockInvocationError(str(exc), code=type(exc).__name__) from exc

        latency_ms = int((time.perf_counter() - start) * 1000)
        blocks = response.get("output", {}).get("message", {}).get("content", [])
        text_parts = [block["text"] for block in blocks if "text" in block]
        usage = response.get("usage", {})

        return ChatCompletionResult(
            text="\n".join(text_parts).strip(),
            input_tokens=usage.get("inputTokens"),
            output_tokens=usage.get("outputTokens"),
            total_tokens=usage.get("totalTokens"),
            stop_reason=response.get("stopReason"),
            latency_ms=latency_ms,
        )

    def chat_stream(self, request: ChatRequest) -> Iterator[StreamEvent]:
        if not request.model.supports_streaming:
            # Graceful fallback to synchronous Converse while keeping SSE contract uniform
            result = self.chat(request)
            if result.text:
                yield StreamEvent(event_type="delta", text=result.text)
            yield StreamEvent(
                event_type="metadata",
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
                total_tokens=result.total_tokens,
                stop_reason=result.stop_reason,
                latency_ms=result.latency_ms,
            )
            return

        kwargs = self._build_kwargs(request)
        session = create_boto_session()
        runtime = session.client("bedrock-runtime", config=BOTO_CONFIG)

        start = time.perf_counter()
        try:
            response = runtime.converse_stream(**kwargs)
        except ClientError as exc:
            raise _translate_client_error(exc) from exc
        except BotoCoreError as exc:
            raise BedrockInvocationError(str(exc), code=type(exc).__name__) from exc

        stream = response.get("stream")
        stop_reason: str | None = None
        input_tokens: int | None = None
        output_tokens: int | None = None
        total_tokens: int | None = None

        try:
            for event in stream:
                if "contentBlockDelta" in event:
                    delta = event["contentBlockDelta"].get("delta", {})
                    if "text" in delta and delta["text"]:
                        yield StreamEvent(event_type="delta", text=delta["text"])
                    elif "reasoningContent" in delta:
                        reasoning_text = delta["reasoningContent"].get("text")
                        if reasoning_text:
                            yield StreamEvent(
                                event_type="reasoning", text=reasoning_text
                            )
                elif "messageStop" in event:
                    stop_reason = event["messageStop"].get("stopReason")
                elif "metadata" in event:
                    usage = event["metadata"].get("usage", {})
                    input_tokens = usage.get("inputTokens", input_tokens)
                    output_tokens = usage.get("outputTokens", output_tokens)
                    total_tokens = usage.get("totalTokens", total_tokens)
        except ClientError as exc:
            raise _translate_client_error(exc) from exc
        except BotoCoreError as exc:
            raise BedrockInvocationError(str(exc), code=type(exc).__name__) from exc
        finally:
            if hasattr(stream, "close"):
                stream.close()

        latency_ms = int((time.perf_counter() - start) * 1000)
        yield StreamEvent(
            event_type="metadata",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            stop_reason=stop_reason,
            latency_ms=latency_ms,
        )
