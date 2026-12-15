"""Notification function in AWS Lambda style: handler(event, context).

The function is stateless: it receives the event `order.processed`, builds the
notification text and "sends" it (in this project it is written to the log,
an email provider would be called here in production).

The same handler could be deployed to AWS Lambda without changes;
server.py only emulates the Lambda runtime locally.
"""
import json
import logging
import time
import uuid

log = logging.getLogger("notification-function")

# Module-level code runs once per container start, like a Lambda cold start.
_COLD = {"value": True}
_STARTED_AT = time.time()

ALLOWED_STATUSES = ("PAID", "PAYMENT_FAILED")


class EventError(ValueError):
    """The event does not follow api/messages.md."""


def validate_event(event) -> None:
    if not isinstance(event, dict):
        raise EventError("event must be a JSON object")
    for field in ("event", "order_id", "status", "total_amount", "currency", "customer_email", "receipt_key"):
        if field not in event:
            raise EventError(f"missing field {field}")
    if event["event"] != "order.processed":
        raise EventError("unexpected event " + str(event["event"]))
    if event["status"] not in ALLOWED_STATUSES:
        raise EventError("unexpected status " + str(event["status"]))
    try:
        uuid.UUID(str(event["order_id"]))
    except ValueError:
        raise EventError("order_id is not a UUID")
    amount = event["total_amount"]
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or amount <= 0:
        raise EventError("total_amount must be a positive number")


def build_message(event: dict) -> str:
    amount = f'{event["total_amount"]:.2f} {event["currency"]}'
    if event["status"] == "PAID":
        return f'Order {event["order_id"]} is paid: {amount}. Receipt: {event["receipt_key"]}'
    return f'Payment for order {event["order_id"]} ({amount}) was declined.'


def handler(event, context=None) -> dict:
    validate_event(event)
    cold_start = _COLD["value"]
    _COLD["value"] = False

    result = {
        "notification_id": str(uuid.uuid4()),
        "channel": "email-simulated",
        "to": event["customer_email"],
        "message": build_message(event),
        "cold_start": cold_start,
    }
    log.info("notification sent: %s", json.dumps(result))
    return result
