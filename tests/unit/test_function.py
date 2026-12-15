"""Unit tests of the notification function (handler and the Lambda emulation server)."""
import uuid

import pytest
from fastapi.testclient import TestClient

from notification import handler as handler_module
from notification.handler import EventError, handler
from notification.server import app


def make_event(status="PAID"):
    order_id = str(uuid.uuid4())
    return {
        "event": "order.processed",
        "order_id": order_id,
        "status": status,
        "total_amount": 3000.0,
        "currency": "KZT",
        "customer_email": "student@narxoz.kz",
        "receipt_key": f"receipts/{order_id}.json" if status == "PAID" else None,
    }


def test_paid_event_builds_notification_with_receipt():
    event = make_event("PAID")
    result = handler(event)
    assert result["to"] == "student@narxoz.kz"
    assert "is paid: 3000.00 KZT" in result["message"]
    assert event["receipt_key"] in result["message"]
    uuid.UUID(result["notification_id"])


def test_failed_payment_event_builds_decline_message():
    result = handler(make_event("PAYMENT_FAILED"))
    assert "was declined" in result["message"]


def test_only_first_invocation_is_cold_start():
    handler_module._COLD["value"] = True  # simulate a fresh container
    assert handler(make_event())["cold_start"] is True
    assert handler(make_event())["cold_start"] is False


@pytest.mark.parametrize("bad_event", [
    None,
    {"event": "order.processed"},
    dict(make_event(), status="UNKNOWN"),
    dict(make_event(), order_id="abc"),
    dict(make_event(), total_amount=-1),
])
def test_invalid_event_raises_error(bad_event):
    with pytest.raises(EventError):
        handler(bad_event)


def test_invoke_endpoint_returns_400_for_invalid_event():
    client = TestClient(app)
    assert client.post("/invoke", json={"event": "wrong"}).status_code == 400
    assert client.post("/invoke", json=make_event()).status_code == 200
