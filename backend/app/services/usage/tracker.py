"""Usage and optional cost tracking service (never invents token counts or prices)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.utils.db import get_db_cursor


def calculate_cost_usd(
    pricing_meta: dict[str, Any] | None,
    input_tokens: int | None,
    output_tokens: int | None,
) -> tuple[Decimal | None, str]:
    """Compute USD estimate only when verified pricing metadata and token counts exist."""
    if not pricing_meta or input_tokens is None and output_tokens is None:
        return None, "unavailable"

    in_rate = pricing_meta.get("input_per_1k")
    out_rate = pricing_meta.get("output_per_1k")
    if in_rate is None and out_rate is None:
        return None, "unavailable"

    total = Decimal("0")
    if input_tokens is not None:
        if in_rate is None:
            return None, "unavailable"
        total += (Decimal(input_tokens) / Decimal(1000)) * Decimal(str(in_rate))
    if output_tokens is not None:
        if out_rate is None:
            return None, "unavailable"
        total += (Decimal(output_tokens) / Decimal(1000)) * Decimal(str(out_rate))

    return total.quantize(Decimal("0.00000001")), "available"


def record_usage_log(
    *,
    user_id: str,
    model_id: str,
    provider_name: str,
    operation_type: str,
    request_status: str,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    pricing_meta: dict[str, Any] | None = None,
    conversation_id: str | None = None,
    message_id: str | None = None,
    attachment_id: str | None = None,
    latency_ms: int | None = None,
    error_code: str | None = None,
) -> None:
    """Persist an auditable usage log entry in PostgreSQL."""
    estimated_cost, pricing_status = calculate_cost_usd(
        pricing_meta, input_tokens, output_tokens
    )
    with get_db_cursor(commit=True) as cur:
        cur.execute(
            """
            INSERT INTO usage_logs (
                user_id,
                conversation_id,
                message_id,
                attachment_id,
                model_id,
                provider_name,
                operation_type,
                input_tokens,
                output_tokens,
                estimated_cost_usd,
                pricing_status,
                request_status,
                latency_ms,
                error_code
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
            """,
            (
                user_id,
                conversation_id,
                message_id,
                attachment_id,
                model_id,
                provider_name,
                operation_type,
                input_tokens,
                output_tokens,
                estimated_cost,
                pricing_status,
                request_status,
                latency_ms,
                error_code,
            ),
        )


def get_usage_summary(user_id: str) -> dict[str, Any]:
    """Aggregate usage totals and per-model breakdowns strictly for the user."""
    with get_db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT
                COUNT(*) AS total_requests,
                COUNT(*) FILTER (WHERE request_status = 'success') AS successful_requests,
                COUNT(*) FILTER (WHERE request_status = 'error') AS failed_requests,
                COALESCE(SUM(input_tokens), 0) AS total_input_tokens,
                COALESCE(SUM(output_tokens), 0) AS total_output_tokens,
                SUM(estimated_cost_usd) FILTER (WHERE pricing_status = 'available') AS known_cost_usd,
                COUNT(*) FILTER (WHERE pricing_status = 'unavailable') AS unpriced_requests
            FROM usage_logs
            WHERE user_id = %s;
            """,
            (user_id,),
        )
        totals = cur.fetchone() or {}

        cur.execute(
            """
            SELECT
                model_id,
                provider_name,
                COUNT(*) AS request_count,
                COALESCE(SUM(input_tokens), 0) AS input_tokens,
                COALESCE(SUM(output_tokens), 0) AS output_tokens,
                SUM(estimated_cost_usd) FILTER (WHERE pricing_status = 'available') AS known_cost_usd,
                BOOL_AND(pricing_status = 'available') AS all_priced
            FROM usage_logs
            WHERE user_id = %s
            GROUP BY model_id, provider_name
            ORDER BY request_count DESC, model_id ASC;
            """,
            (user_id,),
        )
        by_model = [
            {
                "model_id": r["model_id"],
                "provider_name": r["provider_name"],
                "request_count": int(r["request_count"]),
                "input_tokens": int(r["input_tokens"]),
                "output_tokens": int(r["output_tokens"]),
                "estimated_cost_usd": (
                    float(r["known_cost_usd"])
                    if r["known_cost_usd"] is not None
                    else None
                ),
                "pricing_status": "available" if r["all_priced"] else "unavailable",
            }
            for r in cur.fetchall()
        ]

    return {
        "totals": {
            "total_requests": int(totals.get("total_requests") or 0),
            "successful_requests": int(totals.get("successful_requests") or 0),
            "failed_requests": int(totals.get("failed_requests") or 0),
            "total_input_tokens": int(totals.get("total_input_tokens") or 0),
            "total_output_tokens": int(totals.get("total_output_tokens") or 0),
            "known_cost_usd": (
                float(totals["known_cost_usd"])
                if totals.get("known_cost_usd") is not None
                else None
            ),
            "has_unpriced_requests": int(totals.get("unpriced_requests") or 0) > 0,
        },
        "by_model": by_model,
    }


def list_usage_logs(user_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
    """Return recent usage log entries strictly for the authenticated user."""
    safe_limit = max(1, min(limit, 200))
    with get_db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT
                id::text AS id,
                conversation_id::text AS conversation_id,
                message_id::text AS message_id,
                model_id,
                provider_name,
                operation_type,
                input_tokens,
                output_tokens,
                estimated_cost_usd,
                pricing_status,
                request_status,
                latency_ms,
                error_code,
                created_at
            FROM usage_logs
            WHERE user_id = %s
            ORDER BY created_at DESC
            LIMIT %s;
            """,
            (user_id, safe_limit),
        )
        rows = cur.fetchall()

    return [
        {
            **r,
            "estimated_cost_usd": (
                float(r["estimated_cost_usd"])
                if r["estimated_cost_usd"] is not None
                else None
            ),
            "created_at": r["created_at"].isoformat() if r.get("created_at") else None,
        }
        for r in rows
    ]
