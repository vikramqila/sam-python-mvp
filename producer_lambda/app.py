"""
Producer Lambda
---------------
Triggered by HTTP API Gateway (POST /send).
Validates the incoming JSON body and enqueues a message to SQS.

Flow: API Gateway → ProducerFunction → SQS

Cold-start detection
--------------------
_IS_COLD_START is True the first time this module is loaded into a fresh
execution environment. After the first handler call flips it to False, all
subsequent invocations on the same warm container see False.
"""

from __future__ import annotations

import json
import logging
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Any

import boto3
from botocore.exceptions import ClientError

# ── Logging ──────────────────────────────────────────────────────────────────
logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

# ── SQS client (initialised at module level → reused across warm invocations) ─
_sqs = boto3.client("sqs")
QUEUE_URL: str = os.environ["QUEUE_URL"]

# ── Required fields in the request body ──────────────────────────────────────
REQUIRED_FIELDS: list[str] = ["message"]

# ── Cold-start detection ──────────────────────────────────────────────────────
# True only on the very first invocation in a fresh execution environment.
_IS_COLD_START: bool = True
# Capture when the module was imported (= start of init phase)
_MODULE_INIT_TIME_MS: float = time.monotonic() * 1000


def _build_response(status_code: int, body: dict[str, Any]) -> dict[str, Any]:
    """Return a valid API Gateway HTTP API response dict."""
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body),
    }


def _parse_body(event: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """Parse and validate the request body. Returns (body, error_message)."""
    raw_body = event.get("body")
    if not raw_body:
        return None, "Request body is required"

    try:
        body = json.loads(raw_body) if isinstance(raw_body, str) else raw_body
    except json.JSONDecodeError:
        return None, "Request body must be valid JSON"

    missing = [f for f in REQUIRED_FIELDS if f not in body]
    if missing:
        return None, f"Missing required fields: {missing}"

    return body, None


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """
    Main Lambda entry point.

    Parameters
    ----------
    event : dict
        API Gateway HTTP API v2 payload.
    context : LambdaContext
        Lambda runtime context (unused directly).

    Returns
    -------
    dict
        HTTP response with statusCode, headers, and body.
        Includes coldStart, initDurationMs, and handlerDurationMs.
    """
    global _IS_COLD_START

    # Capture cold-start state BEFORE flipping the flag
    is_cold = _IS_COLD_START
    _IS_COLD_START = False  # all subsequent calls on this container = warm

    handler_start_ms = time.monotonic() * 1000
    # initDurationMs = elapsed from module load to first handler call
    init_duration_ms = round(handler_start_ms - _MODULE_INIT_TIME_MS, 2)

    logger.info(
        "Invocation | cold_start=%s | init_duration_ms=%s",
        is_cold,
        init_duration_ms if is_cold else "n/a",
    )
    logger.info("Received event: %s", json.dumps(event))

    # ── 1. Parse & validate ───────────────────────────────────────────────
    body, error = _parse_body(event)
    if error:
        logger.warning("Validation error: %s", error)
        return _build_response(400, {"error": error})

    # ── 2. Build the SQS message ──────────────────────────────────────────
    message_id = str(uuid.uuid4())
    sqs_payload = {
        "messageId": message_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source": "api-gateway",
        "payload": body,
    }

    # ── 3. Send to SQS ────────────────────────────────────────────────────
    sqs_start_ms = time.monotonic() * 1000
    try:
        response = _sqs.send_message(
            QueueUrl=QUEUE_URL,
            MessageBody=json.dumps(sqs_payload),
            MessageAttributes={
                "source": {
                    "DataType": "String",
                    "StringValue": "api-gateway",
                },
            },
        )
    except ClientError as exc:
        logger.error("Failed to send message to SQS: %s", exc, exc_info=True)
        return _build_response(500, {"error": "Failed to enqueue message"})

    sqs_duration_ms = round(time.monotonic() * 1000 - sqs_start_ms, 2)
    sqs_message_id = response.get("MessageId", "unknown")
    handler_duration_ms = round(time.monotonic() * 1000 - handler_start_ms, 2)

    logger.info(
        "Message enqueued | messageId=%s | sqsMessageId=%s | sqs_ms=%s | handler_ms=%s",
        message_id,
        sqs_message_id,
        sqs_duration_ms,
        handler_duration_ms,
    )

    return _build_response(
        202,
        {
            "status": "accepted",
            "messageId": message_id,
            "sqsMessageId": sqs_message_id,
            # ── Timing telemetry ──────────────────────────────────────
            "coldStart": is_cold,
            "initDurationMs": init_duration_ms if is_cold else None,
            "handlerDurationMs": handler_duration_ms,
            "sqsDurationMs": sqs_duration_ms,
        },
    )
