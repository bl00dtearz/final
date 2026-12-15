"""order-service: REST API of the order processing system.

POST /orders saves the order in MongoDB with status PENDING, puts a message
into RabbitMQ and returns 202 immediately. Payment is done later by payment-worker.
The service keeps no data in memory, so any number of instances can run behind nginx.
"""
import logging
import os
import socket
import uuid
from datetime import datetime, timezone
from typing import List

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from .publisher import PublishError, RabbitPublisher
from .storage import MongoOrderRepository, StorageError

# Name of this instance; returned in every response to prove load balancing.
INSTANCE_NAME = os.getenv("INSTANCE_NAME", socket.gethostname())

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [" + INSTANCE_NAME + "] %(message)s")
log = logging.getLogger("order-service")

# Simple email check; full RFC validation is not needed for this project.
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$"


class OrderItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")
    quantity: int = Field(ge=1, le=100)
    unit_price: float = Field(gt=0, le=100000)


class OrderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")  # unknown fields are rejected
    customer_email: str = Field(max_length=254, pattern=EMAIL_PATTERN)
    items: List[OrderItem] = Field(min_length=1, max_length=20)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def error(status: int, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": detail, "served_by": INSTANCE_NAME})


def create_app(repo=None, publisher=None) -> FastAPI:
    """Factory: tests pass fake repo/publisher, production uses MongoDB and RabbitMQ.

    Started with `uvicorn --factory order_service.main:create_app`.
    """
    app = FastAPI(title="order-service", version="1.0.0")
    app.state.repo = repo or MongoOrderRepository(os.environ["MONGO_URI"])
    app.state.publisher = publisher or RabbitPublisher(os.environ["RABBITMQ_URL"])

    @app.middleware("http")
    async def add_served_by_header(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Served-By"] = INSTANCE_NAME
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError):
        # Same as FastAPI default (422), plus served_by. Input values are not echoed back.
        errors = [{"loc": e["loc"], "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": errors, "served_by": INSTANCE_NAME})

    @app.post("/orders", status_code=202)
    def create_order(order: OrderCreate):
        order_id = str(uuid.uuid4())
        total = round(sum(i.quantity * i.unit_price for i in order.items), 2)
        created_at = now_iso()
        doc = {
            "_id": order_id,
            "status": "PENDING",
            "customer_email": order.customer_email,
            "items": [i.model_dump() for i in order.items],
            "total_amount": total,
            "currency": "KZT",
            "receipt_key": None,
            "notification": None,
            "created_at": created_at,
            "updated_at": created_at,
        }
        # 1) Save state first: if the database is down, nothing is queued.
        try:
            app.state.repo.insert(doc)
        except StorageError as exc:
            log.error("MongoDB unavailable on insert: %s", exc)
            return error(503, "storage unavailable, try again later")

        # 2) Then queue the job (message format: api/messages.md).
        message = {
            "message_version": "1.0",
            "event": "order.created",
            "order_id": order_id,
            "total_amount": total,
            "currency": "KZT",
            "customer_email": order.customer_email,
            "created_at": created_at,
        }
        try:
            app.state.publisher.publish(message)
        except PublishError as exc:
            log.error("RabbitMQ unavailable, order %s not queued: %s", order_id, exc)
            try:
                app.state.repo.set_status(order_id, "QUEUE_FAILED")
            except StorageError:
                pass
            return error(503, "queue unavailable, try again later")

        log.info("order %s accepted, total=%.2f", order_id, total)
        return {"order_id": order_id, "status": "PENDING", "served_by": INSTANCE_NAME}

    @app.get("/orders/{order_id}")
    def get_order(order_id: str):
        try:
            uuid.UUID(order_id)
        except ValueError:
            return error(400, "order_id must be a UUID")
        try:
            doc = app.state.repo.get(order_id)
        except StorageError as exc:
            log.error("MongoDB unavailable on read: %s", exc)
            return error(503, "storage unavailable, try again later")
        if doc is None:
            return error(404, "order not found")
        doc.pop("lock_until", None)  # internal worker field
        doc["order_id"] = doc.pop("_id")
        doc["served_by"] = INSTANCE_NAME
        return doc

    @app.get("/health")
    def health():
        # Liveness: the process answers. Used by Docker healthcheck.
        return {"status": "ok", "served_by": INSTANCE_NAME}

    @app.get("/ready")
    def ready():
        # Readiness: dependencies are reachable.
        checks = {"mongodb": "ok", "rabbitmq": "ok"}
        try:
            app.state.repo.ping()
        except StorageError:
            checks["mongodb"] = "unavailable"
        try:
            app.state.publisher.ping()
        except PublishError:
            checks["rabbitmq"] = "unavailable"
        ok = all(v == "ok" for v in checks.values())
        body = {"status": "ok" if ok else "unavailable", "served_by": INSTANCE_NAME, "checks": checks}
        return JSONResponse(status_code=200 if ok else 503, content=body)

    return app
