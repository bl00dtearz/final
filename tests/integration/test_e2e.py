"""End-to-end tests against the running stack (docker compose up).

Run: pytest -m integration
They go through nginx exactly like a real client.
"""
import os
import time

import pytest
import requests

BASE_URL = os.getenv("BASE_URL", "http://localhost:8080")
pytestmark = pytest.mark.integration


def wait_for_status(order_id, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = requests.get(f"{BASE_URL}/orders/{order_id}", timeout=5).json()
        if body["status"] in ("PAID", "PAYMENT_FAILED") and body.get("notification"):
            return body
        time.sleep(1)
    pytest.fail(f"order {order_id} was not processed in {timeout} s, last state: {body}")


def create(amount):
    order = {"customer_email": "e2e@narxoz.kz",
             "items": [{"product_id": "SKU-E2E", "quantity": 1, "unit_price": amount}]}
    response = requests.post(f"{BASE_URL}/orders", json=order, timeout=5)
    assert response.status_code == 202, response.text
    return response.json()["order_id"]


def test_order_goes_through_queue_worker_and_function():
    body = wait_for_status(create(1200.0))
    assert body["status"] == "PAID"
    assert body["receipt_key"].startswith("receipts/")
    assert body["notification"] == "SENT"


def test_large_order_is_declined_end_to_end():
    body = wait_for_status(create(60000.0))
    assert body["status"] == "PAYMENT_FAILED"
    assert body["receipt_key"] is None


def test_nginx_distributes_requests_between_two_instances():
    served_by = {requests.get(f"{BASE_URL}/health", timeout=5).json()["served_by"] for _ in range(10)}
    assert served_by == {"order-service-1", "order-service-2"}
