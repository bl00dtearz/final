"""Business logic of payment-worker, independent of RabbitMQ.

process_message() is called for every message from the queue `orders.created`.
Dependencies (store, receipts, notifier) are passed in, so unit tests can use fakes.

Order of steps (important for reliability):
  1. validate the message            -> InvalidMessage => message goes to the DLQ
  2. claim the order atomically      -> a duplicate of a finished order is skipped (idempotency)
  3. charge the payment (simulated)
  4. save the receipt to MinIO (only PAID)
  5. save the final status to MongoDB
  6. call the notification function  -> its failure does not lose the payment
The caller sends ack to RabbitMQ only after this function returns.
"""
import logging
import uuid

from .payment import charge

log = logging.getLogger("payment-worker")

REQUIRED_FIELDS = {
    "message_version": str,
    "event": str,
    "order_id": str,
    "total_amount": (int, float),
    "currency": str,
    "customer_email": str,
    "created_at": str,
}


FINAL_STATUSES = ("PAID", "PAYMENT_FAILED", "QUEUE_FAILED")


class InvalidMessage(Exception):
    """The message can never be processed (bad format or unknown order)."""


class RetryLater(Exception):
    """The order is being processed by someone else right now: retry the message later."""


def validate_message(msg) -> dict:
    if not isinstance(msg, dict):
        raise InvalidMessage("message must be a JSON object")
    for field, ftype in REQUIRED_FIELDS.items():
        if field not in msg:
            raise InvalidMessage(f"missing field {field}")
        if not isinstance(msg[field], ftype) or isinstance(msg[field], bool):
            raise InvalidMessage(f"wrong type of field {field}")
    if msg["event"] != "order.created":
        raise InvalidMessage("unexpected event " + msg["event"])
    if msg["message_version"].split(".")[0] != "1":
        raise InvalidMessage("unsupported message_version " + msg["message_version"])
    try:
        uuid.UUID(msg["order_id"])
    except ValueError:
        raise InvalidMessage("order_id is not a UUID")
    if msg["total_amount"] <= 0:
        raise InvalidMessage("total_amount must be > 0")
    return msg


def process_message(msg, store, receipts, notifier, payment_delay: float = 0.0) -> str:
    """Process one order. Returns the result: PAID, PAYMENT_FAILED or DUPLICATE."""
    msg = validate_message(msg)
    order_id = msg["order_id"]

    order = store.claim(order_id)
    if order is None:
        existing = store.get(order_id)
        if existing is None:
            raise InvalidMessage(f"order {order_id} does not exist")
        if existing["status"] in FINAL_STATUSES:
            # Already processed: a duplicate message is acknowledged, nothing is charged again.
            log.info("order %s already %s, duplicate message skipped", order_id, existing["status"])
            return "DUPLICATE"
        # PROCESSING with a valid lease: another worker is working on it, or a worker crashed
        # and the lease (30 s) has not expired yet. The message is returned to the queue.
        raise RetryLater(f"order {order_id} is locked until {existing.get('lock_until')}")

    # The amount is taken from the database, not from the message (the database is the source of truth).
    amount = order["total_amount"]
    status = "PAID" if charge(order_id, amount, delay=payment_delay) else "PAYMENT_FAILED"

    receipt_key = None
    if status == "PAID":
        receipt_key = receipts.put_receipt(order_id, {
            "order_id": order_id,
            "total_amount": amount,
            "currency": order["currency"],
            "customer_email": order["customer_email"],
        })

    store.finish(order_id, status, receipt_key)
    log.info("order %s -> %s", order_id, status)

    event = {
        "event": "order.processed",
        "order_id": order_id,
        "status": status,
        "total_amount": amount,
        "currency": order["currency"],
        "customer_email": order["customer_email"],
        "receipt_key": receipt_key,
    }
    try:
        notifier.notify(event)
        store.set_notification(order_id, "SENT")
    except Exception as exc:  # the function is down: the payment result is already saved
        log.error("notification for order %s failed: %s", order_id, exc)
        store.set_notification(order_id, "FAILED")
    return status
