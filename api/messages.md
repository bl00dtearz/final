# Message Contract

Contract version: **1.0**

This file describes every asynchronous message in the system. Any change here goes
through a pull request approved by both team members, and `message_version` is increased.

## 1. Queue `orders.created` (RabbitMQ)

| Property | Value |
|---|---|
| Broker | RabbitMQ (`rabbitmq:5672`) |
| Exchange | default exchange `""` |
| Routing key / queue | `orders.created` |
| Queue arguments | `durable=true`, `x-dead-letter-exchange=""`, `x-dead-letter-routing-key=orders.dlq` |
| Dead-letter queue | `orders.dlq` (durable) — messages that can never be processed |
| Delivery mode | `2` (persistent) |
| Content type | `application/json`, UTF-8 |
| Producer | `order-service` |
| Consumer | `payment-worker` (`prefetch_count=1`, manual ack) |

Both producer and consumer declare the queue with **exactly the same arguments**,
otherwise RabbitMQ returns `PRECONDITION_FAILED`.

### Message `order.created`

```json
{
  "message_version": "1.0",
  "event": "order.created",
  "order_id": "3f6c1a2e-5b7d-4e8f-9a0b-1c2d3e4f5a6b",
  "total_amount": 3000.0,
  "currency": "KZT",
  "customer_email": "student@narxoz.kz",
  "created_at": "2026-12-11T10:00:00+00:00"
}
```

| Field | Type | Required | Rules |
|---|---|---|---|
| `message_version` | string | yes | `"1.0"` |
| `event` | string | yes | always `"order.created"` |
| `order_id` | string (UUID v4) | yes | `_id` of the document in MongoDB `orders` |
| `total_amount` | number | yes | `> 0`, calculated by the API |
| `currency` | string | yes | `"KZT"` |
| `customer_email` | string | yes | already validated by the API |
| `created_at` | string (ISO 8601, UTC) | yes | time the order was saved |

### Delivery guarantees and processing rules

* **At-least-once delivery.** The worker sends `ack` only **after** the result is saved
  in MongoDB. If the worker crashes before `ack`, RabbitMQ redelivers the message.
* **Idempotency.** The worker atomically changes the order status
  `PENDING -> PROCESSING` (`find_one_and_update`). A second copy of a message whose order
  is already final (`PAID`, `PAYMENT_FAILED`) is acknowledged without charging again.
* **Lease.** A `PROCESSING` order has `lock_until = now + 30 s`. While the lease is valid,
  another copy of the message is returned to the queue (`nack`, requeue). After the lease
  expires the order can be claimed again; this covers a worker that crashed in the middle.
* **Invalid message** (not JSON, missing field, unknown `order_id`): `reject(requeue=false)`
  → the message goes to `orders.dlq`.
* **Temporary error** (MongoDB / MinIO unavailable): `nack(requeue=true)` after a 2 s pause.

## 2. Function invocation `order.processed` (payment-worker → notification-function)

The notification function emulates AWS Lambda. The worker invokes it over HTTP:

`POST http://notification-function:9000/invoke` — body is the event, timeout **5 s**,
up to **3 attempts** with 1 s pause.

### Event

```json
{
  "event": "order.processed",
  "order_id": "3f6c1a2e-5b7d-4e8f-9a0b-1c2d3e4f5a6b",
  "status": "PAID",
  "total_amount": 3000.0,
  "currency": "KZT",
  "customer_email": "student@narxoz.kz",
  "receipt_key": "receipts/3f6c1a2e-5b7d-4e8f-9a0b-1c2d3e4f5a6b.json"
}
```

| Field | Type | Required | Rules |
|---|---|---|---|
| `event` | string | yes | `"order.processed"` |
| `order_id` | string (UUID) | yes | |
| `status` | string | yes | `"PAID"` or `"PAYMENT_FAILED"` |
| `total_amount` | number | yes | `> 0` |
| `currency` | string | yes | `"KZT"` |
| `customer_email` | string | yes | |
| `receipt_key` | string or null | yes | object key in MinIO for `PAID`, `null` otherwise |

### Response `200`

```json
{
  "notification_id": "9b1e...",
  "channel": "email-simulated",
  "to": "student@narxoz.kz",
  "message": "Order 3f6c... is paid: 3000.00 KZT. Receipt: receipts/3f6c....json",
  "cold_start": false
}
```

Errors: `400` — invalid event (`{"detail": "..."}`), `5xx` — function failure.
If all 3 attempts fail, the worker keeps the order status and sets `notification = "FAILED"`.

## 3. Receipt object (payment-worker → MinIO / S3)

* Bucket: `receipts` (created by the worker at start-up if missing)
* Key: `receipts/{order_id}.json`
* Content type: `application/json`

```json
{
  "order_id": "3f6c...",
  "total_amount": 3000.0,
  "currency": "KZT",
  "customer_email": "student@narxoz.kz",
  "paid_at": "2026-12-11T10:00:02+00:00"
}
```

## Change history

| Version | Date | Change | PR |
|---|---|---|---|
| 1.0 | 2026-12-11 | First version agreed by both members | (link to the contract PR) |
