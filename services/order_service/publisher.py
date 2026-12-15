"""RabbitMQ producer for order-service.

A new connection is opened for each publish. It is slower than a shared
connection, but it is simple and safe: FastAPI runs sync endpoints in several
threads, and a pika connection must not be shared between threads.
"""
import json

import pika
from pika.exceptions import AMQPError

QUEUE = "orders.created"
DLQ = "orders.dlq"
# Must be identical in order-service and payment-worker (see api/messages.md).
QUEUE_ARGS = {"x-dead-letter-exchange": "", "x-dead-letter-routing-key": DLQ}


class PublishError(Exception):
    """RabbitMQ is unavailable."""


class RabbitPublisher:
    def __init__(self, url: str):
        self.params = pika.URLParameters(url)
        self.params.socket_timeout = 3
        self.params.blocked_connection_timeout = 3

    def _declare(self, channel) -> None:
        channel.queue_declare(queue=DLQ, durable=True)
        channel.queue_declare(queue=QUEUE, durable=True, arguments=QUEUE_ARGS)

    def publish(self, message: dict) -> None:
        try:
            connection = pika.BlockingConnection(self.params)
            try:
                channel = connection.channel()
                self._declare(channel)
                channel.confirm_delivery()  # broker confirms the message was stored
                channel.basic_publish(
                    exchange="",
                    routing_key=QUEUE,
                    body=json.dumps(message).encode("utf-8"),
                    properties=pika.BasicProperties(content_type="application/json", delivery_mode=2),
                )
            finally:
                connection.close()
        except (AMQPError, OSError) as exc:
            raise PublishError(str(exc)) from exc

    def ping(self) -> None:
        try:
            pika.BlockingConnection(self.params).close()
        except (AMQPError, OSError) as exc:
            raise PublishError(str(exc)) from exc
