"""Unit tests of order-service. MongoDB and RabbitMQ are replaced by in-memory fakes."""
import uuid

import pytest
from fastapi.testclient import TestClient

from order_service.main import create_app
from order_service.publisher import PublishError
from order_service.storage import StorageError

VALID_ORDER = {
    "customer_email": "student@narxoz.kz",
    "items": [
        {"product_id": "SKU-001", "quantity": 2, "unit_price": 1500.0},
        {"product_id": "SKU-002", "quantity": 1, "unit_price": 500.0},
    ],
}


class FakeRepo:
    def __init__(self, broken=False):
        self.docs = {}
        self.broken = broken

    def _check(self):
        if self.broken:
            raise StorageError("no primary")

    def insert(self, doc):
        self._check()
        self.docs[doc["_id"]] = dict(doc)

    def get(self, order_id):
        self._check()
        doc = self.docs.get(order_id)
        return dict(doc) if doc else None

    def set_status(self, order_id, status):
        self._check()
        self.docs[order_id]["status"] = status

    def ping(self):
        self._check()


class FakePublisher:
    def __init__(self, broken=False):
        self.messages = []
        self.broken = broken

    def publish(self, message):
        if self.broken:
            raise PublishError("connection refused")
        self.messages.append(message)

    def ping(self):
        if self.broken:
            raise PublishError("connection refused")


@pytest.fixture
def deps():
    return FakeRepo(), FakePublisher()


@pytest.fixture
def client(deps):
    return TestClient(create_app(repo=deps[0], publisher=deps[1]))


def test_create_order_returns_202_and_id(client, deps):
    response = client.post("/orders", json=VALID_ORDER)
    assert response.status_code == 202
    body = response.json()
    uuid.UUID(body["order_id"])  # a valid UUID
    assert body["status"] == "PENDING"
    assert body["served_by"]
    assert response.headers["X-Served-By"] == body["served_by"]


def test_create_order_saves_state_and_publishes_contract_message(client, deps):
    repo, publisher = deps
    order_id = client.post("/orders", json=VALID_ORDER).json()["order_id"]
    assert repo.docs[order_id]["status"] == "PENDING"
    assert repo.docs[order_id]["total_amount"] == 3500.0  # 2*1500 + 1*500, computed by server
    message = publisher.messages[0]
    # Fields from api/messages.md v1.0
    assert set(message) == {"message_version", "event", "order_id", "total_amount",
                            "currency", "customer_email", "created_at"}
    assert message["event"] == "order.created"
    assert message["order_id"] == order_id


def test_get_order_returns_saved_order(client):
    order_id = client.post("/orders", json=VALID_ORDER).json()["order_id"]
    response = client.get(f"/orders/{order_id}")
    assert response.status_code == 200
    assert response.json()["order_id"] == order_id
    assert response.json()["status"] == "PENDING"


@pytest.mark.parametrize("bad_order", [
    {"customer_email": "not-an-email", "items": VALID_ORDER["items"]},
    {"customer_email": "a@b.kz", "items": []},
    {"customer_email": "a@b.kz", "items": [{"product_id": "X", "quantity": 0, "unit_price": 10}]},
    {"customer_email": "a@b.kz", "items": [{"product_id": "X", "quantity": 1, "unit_price": -5}]},
    {"customer_email": "a@b.kz", "items": [{"product_id": "X; DROP", "quantity": 1, "unit_price": 5}]},
    {"customer_email": "a@b.kz", "items": VALID_ORDER["items"], "status": "PAID"},
])
def test_invalid_order_is_rejected_with_422(client, deps, bad_order):
    response = client.post("/orders", json=bad_order)
    assert response.status_code == 422
    assert deps[1].messages == []  # nothing was queued


def test_quantity_boundaries(client):
    item = {"product_id": "SKU-1", "unit_price": 1.0}
    assert client.post("/orders", json={"customer_email": "a@b.kz", "items": [dict(item, quantity=1)]}).status_code == 202
    assert client.post("/orders", json={"customer_email": "a@b.kz", "items": [dict(item, quantity=100)]}).status_code == 202
    assert client.post("/orders", json={"customer_email": "a@b.kz", "items": [dict(item, quantity=101)]}).status_code == 422


def test_get_order_with_invalid_id_returns_400(client):
    response = client.get("/orders/123-not-uuid")
    assert response.status_code == 400


def test_get_unknown_order_returns_404(client):
    response = client.get(f"/orders/{uuid.uuid4()}")
    assert response.status_code == 404


def test_storage_unavailable_returns_503_and_nothing_is_queued():
    publisher = FakePublisher()
    client = TestClient(create_app(repo=FakeRepo(broken=True), publisher=publisher))
    response = client.post("/orders", json=VALID_ORDER)
    assert response.status_code == 503
    assert "storage unavailable" in response.json()["detail"]
    assert publisher.messages == []


def test_queue_unavailable_returns_503_and_marks_order():
    repo = FakeRepo()
    client = TestClient(create_app(repo=repo, publisher=FakePublisher(broken=True)))
    response = client.post("/orders", json=VALID_ORDER)
    assert response.status_code == 503
    assert [d["status"] for d in repo.docs.values()] == ["QUEUE_FAILED"]


def test_ready_reports_unavailable_dependency():
    client = TestClient(create_app(repo=FakeRepo(broken=True), publisher=FakePublisher()))
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json()["checks"] == {"mongodb": "unavailable", "rabbitmq": "ok"}
