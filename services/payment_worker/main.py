"""payment-worker entry point: consumes the queue `orders.created`.

ack is sent only after process_message() has saved the result in MongoDB.
If the worker crashes before ack, RabbitMQ delivers the message again,
and the idempotent claim in MongoDB prevents a double payment.
"""
import json
import logging
import os
import time

import pika
from pika.exceptions import AMQPConnectionError

from .adapters import FunctionNotifier, MongoOrderStore, S3ReceiptStorage, TemporaryError
from .processor import InvalidMessage, RetryLater, process_message

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [payment-worker] %(message)s")
log = logging.getLogger("payment-worker")

QUEUE = "orders.created"
DLQ = "orders.dlq"
# Must be identical in order-service and payment-worker (see api/messages.md).
QUEUE_ARGS = {"x-dead-letter-exchange": "", "x-dead-letter-routing-key": DLQ}


def build_dependencies():
    store = MongoOrderStore(os.environ["MONGO_URI"])
    receipts = S3ReceiptStorage(
        endpoint=os.environ["S3_ENDPOINT"],
        access_key=os.environ["S3_ACCESS_KEY"],
        secret_key=os.environ["S3_SECRET_KEY"],
        bucket=os.getenv("S3_BUCKET", "receipts"),
    )
    notifier = FunctionNotifier(os.environ["FUNCTION_URL"])
    return store, receipts, notifier


def run():
    store, receipts, notifier = build_dependencies()
    delay = float(os.getenv("PAYMENT_DELAY_SECONDS", "2"))

    def on_message(channel, method, properties, body):
        try:
            result = process_message(json.loads(body), store, receipts, notifier, payment_delay=delay)
            channel.basic_ack(method.delivery_tag)  # only after the result is saved
            log.info("message acked, result=%s", result)
        except (InvalidMessage, json.JSONDecodeError) as exc:
            log.error("invalid message -> DLQ: %s", exc)
            channel.basic_reject(method.delivery_tag, requeue=False)
        except (TemporaryError, RetryLater) as exc:
            log.warning("temporary error, message will be retried: %s", exc)
            time.sleep(2)
            channel.basic_nack(method.delivery_tag, requeue=True)

    while True:  # reconnect loop: RabbitMQ may restart
        try:
            receipts.ensure_bucket()
            connection = pika.BlockingConnection(pika.URLParameters(os.environ["RABBITMQ_URL"]))
            channel = connection.channel()
            channel.queue_declare(queue=DLQ, durable=True)
            channel.queue_declare(queue=QUEUE, durable=True, arguments=QUEUE_ARGS)
            channel.basic_qos(prefetch_count=1)  # one message at a time per worker
            channel.basic_consume(queue=QUEUE, on_message_callback=on_message)
            log.info("waiting for messages in %s", QUEUE)
            channel.start_consuming()
        except (AMQPConnectionError, TemporaryError, OSError) as exc:
            log.warning("connection problem, retry in 3 s: %s", exc)
            time.sleep(3)
        except Exception as exc:  # e.g. MinIO not ready yet at start-up
            log.warning("start-up problem, retry in 3 s: %s", exc)
            time.sleep(3)


if __name__ == "__main__":
    run()
