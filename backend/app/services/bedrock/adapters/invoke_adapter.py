"""Specialized InvokeModel adapter for non-Converse text models."""

from __future__ import annotations

import json
import time
from typing import Any, Iterator

from botocore.exceptions import BotoCoreError, ClientError

from app.services.bedrock.adapters.base import (
    BaseModelAdapter,
    BedrockInvocationError,
    CapabilityError,
    ChatCompletionResult,
    ChatRequest,
    StreamEvent,
)
from app.services.bedrock.adapters.converse_adapter import _translate_client_error
from app.services.bedrock.client import BOTO_CONFIG, create_boto_session


class SpecializedInvokeAdapter(BaseModelAdapter):
    """Fallback adapter using InvokeModel for text models outside Bedrock Converse."""

    @staticmethod
    def _build_payload(request: ChatRequest) -> dict[str, Any]:
        if any(msg.images for msg in request.messages):
            raise CapabilityError(
                "Images require a vision-capable Converse model."
            )

        prompt_lines: list[str] = []
        if request.system_prompt and request.system_prompt.strip():
            prompt_lines.append(f"System: {request.system_prompt.strip()}")
        for msg in request.messages:
            prefix = "User" if msg.role == "user" else "Assistant"
            prompt_lines.append(f"{prefix}: {msg.text}")
        prompt_lines.append("Assistant:")
        joined_prompt = "\n\n".join(prompt_lines)

        model_id = request.model.target_invoke_id.lower()
        if "titan-text" in model_id:
            return {
                "inputText": joined_prompt,
                "textGenerationConfig": {
                    "maxTokenCount": request.max_tokens,
                    "temperature": request.temperature,
                },
            }
        if "ai21.j2" in model_id:
            return {
                "prompt": joined_prompt,
                "maxTokens": request.max_tokens,
                "temperature": request.temperature,
            }
        # Generic prompt payload fallback
        return {
            "prompt": joined_prompt,
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
        }

    @staticmethod
    def _extract_reply_and_tokens(
        body: dict[str, Any],
    ) -> tuple[str, int | None, int | None, str | None]:
        if "results" in body and body["results"]:
            first = body["results"][0]
            return (
                first.get("outputText", "").strip(),
                body.get("inputTextTokenCount"),
                first.get("tokenCount"),
                first.get("completionReason"),
            )
        if "completions" in body and body["completions"]:
            first = body["completions"][0]
            return (
                first.get("data", {}).get("text", "").strip(),
                None,
                None,
                first.get("finishReason", {}).get("reason"),
            )
        for key in ("completion", "generation", "output", "text"):
            if isinstance(body.get(key), str):
                return body[key].strip(), None, None, None
        return "", None, None, None

    def chat(self, request: ChatRequest) -> ChatCompletionResult:
        if not request.model.supports_chat:
            raise CapabilityError(
                f"Model {request.model.model_id} is not a text-chat model."
            )

        payload = self._build_payload(request)
        session = create_boto_session()
        runtime = session.client("bedrock-runtime", config=BOTO_CONFIG)
        start = time.perf_counter()

        try:
            response = runtime.invoke_model(
                modelId=request.model.target_invoke_id,
                contentType="application/json",
                accept="application/json",
                body=json.dumps(payload),
            )
        except ClientError as exc:
            raise _translate_client_error(exc) from exc
        except BotoCoreError as exc:
            raise BedrockInvocationError(str(exc), code=type(exc).__name__) from exc

        latency_ms = int((time.perf_counter() - start) * 1000)
        parsed = json.loads(response["body"].read().decode("utf-8"))
        text, in_tok, out_tok, stop_reason = self._extract_reply_and_tokens(parsed)
        total_tok = (
            (in_tok + out_tok)
            if in_tok is not None and out_tok is not None
            else None
        )

        return ChatCompletionResult(
            text=text,
            input_tokens=in_tok,
            output_tokens=out_tok,
            total_tokens=total_tok,
            stop_reason=stop_reason,
            latency_ms=latency_ms,
        )

    def chat_stream(self, request: ChatRequest) -> Iterator[StreamEvent]:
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
