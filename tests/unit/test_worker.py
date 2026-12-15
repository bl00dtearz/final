"""Unit tests of payment-worker logic. MongoDB, MinIO and the function are fakes."""
import uuid

import pytest

from payment_worker.processor import InvalidMessage, RetryLater, process_message


def make_message(order_id, amount=3000.0):
    return {
        "message_version": "1.0",
        "event": "order.created",
        "order_id": order_id,
        "total_amount": amount,
        "currency": "KZT",
        "customer_email": "student@narxoz.kz",
        "created_at": "2026-12-11T10:00:00+00:00",
    }


class FakeStore:
    """Imitates MongoOrderStore: claim works only for PENDING orders."""

    def __init__(self):
        self.orders = {}
        self.claims = 0

    def add(self, amount=3000.0, status="PENDING"):
        order_id = str(uuid.uuid4())
        self.orders[order_id] = {"_id": order_id, "status": status, "total_amount": amount,
                                 "currency": "KZT", "customer_email": "student@narxoz.kz"}
        return order_id

    def claim(self, order_id):
        order = self.orders.get(order_id)
        if order and order["status"] == "PENDING":
            order["status"] = "PROCESSING"
            self.claims += 1
            return dict(order)
        return None

    def get(self, order_id):
        return self.orders.get(order_id)

    def finish(self, order_id, status, receipt_key):
        self.orders[order_id].update(status=status, receipt_key=receipt_key)

    def set_notification(self, order_id, value):
        self.orders[order_id]["notification"] = value


class FakeReceipts:
    def __init__(self):
        self.saved = {}

    def put_receipt(self, order_id, data):
        key = f"receipts/{order_id}.json"
        self.saved[key] = data
        return key


class FakeNotifier:
    def __init__(self, broken=False):
        self.events = []
        self.broken = broken

    def notify(self, event):
        if self.broken:
            raise RuntimeError("function unavailable")
        self.events.append(event)


@pytest.fixture
def env():
    return FakeStore(), FakeReceipts(), FakeNotifier()


def test_order_within_limit_is_paid_with_receipt_and_notification(env):
    store, receipts, notifier = env
    order_id = store.add(amount=3000.0)
    assert process_message(make_message(order_id), store, receipts, notifier) == "PAID"
    assert store.orders[order_id]["status"] == "PAID"
    assert store.orders[order_id]["receipt_key"] == f"receipts/{order_id}.json"
    assert f"receipts/{order_id}.json" in receipts.saved
    assert store.orders[order_id]["notification"] == "SENT"
    assert notifier.events[0]["status"] == "PAID"


def test_order_over_limit_is_declined_without_receipt(env):
    store, receipts, notifier = env
    order_id = store.add(amount=50000.01)
    assert process_message(make_message(order_id, 50000.01), store, receipts, notifier) == "PAYMENT_FAILED"
    assert store.orders[order_id]["receipt_key"] is None
    assert receipts.saved == {}
    assert notifier.events[0]["status"] == "PAYMENT_FAILED"


def test_payment_limit_boundary_is_paid(env):
    store, receipts, notifier = env
    order_id = store.add(amount=50000.0)  # exactly the limit
    assert process_message(make_message(order_id, 50000.0), store, receipts, notifier) == "PAID"


def test_duplicate_message_does_not_charge_twice(env):
    store, receipts, notifier = env
    order_id = store.add()
    message = make_message(order_id)
    assert process_message(message, store, receipts, notifier) == "PAID"
    assert process_message(message, store, receipts, notifier) == "DUPLICATE"
    assert store.claims == 1
    assert len(notifier.events) == 1


def test_message_for_order_in_progress_is_retried_later(env):
    store, receipts, notifier = env
    order_id = store.add(status="PROCESSING")  # another worker holds the lease
    with pytest.raises(RetryLater):
        process_message(make_message(order_id), store, receipts, notifier)


@pytest.mark.parametrize("broken", [
    "not a dict",
    {"event": "order.created"},  # missing fields
    dict(make_message(str(uuid.uuid4())), order_id="123"),  # not a UUID
    dict(make_message(str(uuid.uuid4())), total_amount=0),
    dict(make_message(str(uuid.uuid4())), message_version="2.0"),
])
def test_invalid_message_is_rejected(env, broken):
    with pytest.raises(InvalidMessage):
        process_message(broken, *env)


def test_message_for_unknown_order_is_rejected(env):
    with pytest.raises(InvalidMessage):
        process_message(make_message(str(uuid.uuid4())), *env)


def test_function_failure_keeps_payment_result(env):
    store, receipts, _ = env
    order_id = store.add()
    assert process_message(make_message(order_id), store, receipts, FakeNotifier(broken=True)) == "PAID"
    assert store.orders[order_id]["status"] == "PAID"
    assert store.orders[order_id]["notification"] == "FAILED"
