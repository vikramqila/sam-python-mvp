"""
Consumer Lambda
---------------
Triggered by SQS (batch of up to 10 records).
Processes each message independently and uses ReportBatchItemFailures
so that only failed items are retried — not the entire batch.

Flow: SQS → ConsumerFunction
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

# ── Logging ──────────────────────────────────────────────────────────────────
logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))


def _process_record(record: dict[str, Any]) -> None:
    """
    Business logic for a single SQS record.

    Replace / extend this function with your actual processing logic,
    e.g. write to DynamoDB, call a downstream service, trigger a step
    function, etc.

    Parameters
    ----------
    record : dict
        A single SQS message record from the event.

    Raises
    ------
    Exception
        Any unhandled exception marks this record as a batch item failure.
    """
    message_id = record.get("messageId", "unknown")
    body_raw = record.get("body", "{}")

    try:
        body: dict[str, Any] = json.loads(body_raw)
    except json.JSONDecodeError as exc:
        # Malformed JSON — log and re-raise so it goes to the DLQ after retries
        logger.error("Invalid JSON body | messageId=%s | error=%s", message_id, exc)
        raise

    inner_payload = body.get("payload", {})
    logger.info(
        "Processing message | messageId=%s | innerMessageId=%s | payload=%s",
        message_id,
        body.get("messageId"),
        json.dumps(inner_payload),
    )

    # ── YOUR PROCESSING LOGIC HERE ────────────────────────────────────────
    # Example: log the message content
    message_text = inner_payload.get("message", "")
    logger.info("Message text: %s", message_text)

    # Simulate additional processing steps:
    # - Validate business rules
    # - Write to database
    # - Call downstream API
    # - Publish SNS notification
    # ─────────────────────────────────────────────────────────────────────

    logger.info("Successfully processed | messageId=%s", message_id)


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """
    Main Lambda entry point.

    Uses the ReportBatchItemFailures response pattern so that individual
    failed records are retried (and eventually go to the DLQ) without
    blocking successful records in the same batch.

    Parameters
    ----------
    event : dict
        SQS event containing a list of Records.
    context : LambdaContext
        Lambda runtime context.

    Returns
    -------
    dict
        batchItemFailures list — empty means full success.
    """
    records: list[dict[str, Any]] = event.get("Records", [])
    logger.info("Received SQS batch | count=%d", len(records))

    batch_item_failures: list[dict[str, str]] = []

    for record in records:
        message_id = record.get("messageId", "unknown")
        try:
            _process_record(record)
        except Exception as exc:  # noqa: BLE001
            logger.error(
                "Failed to process record | messageId=%s | error=%s",
                message_id,
                exc,
                exc_info=True,
            )
            # Report this item as failed — SQS will retry it independently
            batch_item_failures.append({"itemIdentifier": message_id})

    success_count = len(records) - len(batch_item_failures)
    logger.info(
        "Batch complete | total=%d | success=%d | failed=%d",
        len(records),
        success_count,
        len(batch_item_failures),
    )

    return {"batchItemFailures": batch_item_failures}
