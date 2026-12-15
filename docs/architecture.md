# Architecture

## 1. Components and data flows

```mermaid
flowchart LR
    C[Client] -->|HTTP :8080| N[nginx<br/>round robin]
    N --> A1[order-service-1]
    N --> A2[order-service-2]
    A1 & A2 -->|insert / find<br/>w=majority| M[(MongoDB rs0<br/>mongo1 / mongo2 / mongo3)]
    A1 & A2 -->|publish order.created| Q[[RabbitMQ<br/>orders.created]]
    Q -->|consume, manual ack| W[payment-worker]
    Q -. invalid messages .-> D[[orders.dlq]]
    W -->|claim, update status| M
    W -->|put receipt| S[(MinIO / S3<br/>bucket receipts)]
    W -->|invoke order.processed| F[notification-function<br/>Lambda emulation]
```

| Component | Technology | Responsibility | Owner |
|---|---|---|---|
| nginx | nginx 1.28 | single entry point, round-robin balancing, skips a failed instance | A |
| order-service ×2 | Python 3.12, FastAPI | validation, save order (PENDING), publish message, 202 + `order_id`, status read | A |
| RabbitMQ | 3.13 | durable queue `orders.created`, dead-letter queue `orders.dlq` | A |
| payment-worker | Python, pika | idempotent processing, payment simulation, receipt, function call | B |
| MongoDB rs0 | MongoDB 7.0, 3 nodes | all state: collection `orders_db.orders` | B |
| MinIO | S3 API | receipt files `receipts/{order_id}.json` | B |
| notification-function | `handler(event, context)` | builds and "sends" the notification | B |

### End-to-end scenario

1. `POST /orders` → nginx → one of the API instances.
2. The API validates input, saves the order with status `PENDING` (w=majority),
   publishes `order.created` to RabbitMQ and returns `202 {order_id, status, served_by}`.
3. The worker claims the order (`PENDING → PROCESSING`) and simulates payment for two seconds.
   On success it writes a receipt to MinIO. It then saves `PAID` or `PAYMENT_FAILED` in MongoDB.
4. The worker invokes the notification function with `order.processed`, records `SENT` or
   `FAILED`, then acknowledges the RabbitMQ delivery. The local function simulates email.
5. The client polls `GET /orders/{id}` and sees the final state.

Order states: `PENDING → PROCESSING → PAID | PAYMENT_FAILED` (`QUEUE_FAILED` if the queue was down).

## 2. Decisions and trade-offs

### Why a queue
Payment is slow and may fail. With a synchronous call the client would wait,
and a failure of the payment part would fail the API request. The queue
decouples them: the API returns after saving and publishing, the worker processes at its own
speed, and messages wait in the durable queue if the worker is down.
**Trade-off:** the result is not immediate (eventual for the client) — the client polls the status.
RabbitMQ was chosen as the local equivalent of SQS: durable queues, manual ack, dead-letter queues.

### Why MongoDB replica set
An order is a document with nested items — a natural fit for a document store.
A replica set of 3 nodes survives the loss of 1 node: a majority (2 of 3) can still
elect a primary. **Trade-off:** 3 nodes cost more memory; writes wait for 2 nodes (`w=majority`).

### Why object storage
MinIO stores JSON receipts separately from MongoDB. The worker uses the S3 API through
`boto3`, so migrating to AWS S3 requires configuring the endpoint, credentials and region.

### Why a load balancer
REST is stateless and the API keeps no data in memory, so any instance can serve any request.
nginx distributes requests round robin; `max_fails=1 fail_timeout=10s` and
`proxy_next_upstream error timeout http_502` move traffic away from a stopped instance.
`served_by` in every response shows which instance answered.

### Why a serverless function
Notifications are a small, event-driven, independent task: it runs only when an order
is finished and needs no permanent server. In AWS it would be a Lambda function that
scales per event. **Limitations:** cold start on the first call (shown by `cold_start: true`),
execution time limit, no local state between calls.

### Reliability of the worker
* `ack` only after the result is saved: a crash before `ack` → the message is delivered again (at-least-once).
* An atomic claim prevents two workers from taking the same pending order at once.
  Redelivery after a final status skips the charge. A 30-second lease permits recovery after a crash.
* A crash after charging but before saving the result can cause a retry. A real payment
  provider would need an idempotency key based on the order ID. A crash after saving
  the result but before notification can leave the notification unsent.
* Invalid messages go to `orders.dlq` instead of blocking the queue.
* If the function is unavailable (3 attempts), the payment result is kept and `notification = FAILED`.

## 3. Consistency and CAP

MongoDB uses a three-member replica set. Writes require a majority (two votes here),
and the API directs reads to the primary. During a partition only a group with a
majority can elect a primary and acknowledge majority writes. This favors consistency
over availability for writes. Reading from the primary alone does not guarantee
linearizable reads. The client uses the default MongoDB read concern.

If the driver cannot select a primary within three seconds, the API can return
`503`. A request that overlaps the election can still succeed if the driver finds a
new primary before its timeout. The order status changes asynchronously after
`202`, so clients poll until they see a final payment status.

### Measured timeline

On 16 December 2026, a local Docker run interrupted `mongo2` with `SIGKILL`.
Times below are relative to the start of the kill command. The probes ran sequentially.

| Elapsed time | Observation |
|---|---|
| 0.456 s | Docker reported the kill complete. |
| 0.481–3.557 s | The first POST returned 503. |
| 3.557–6.980 s | GET for an existing order returned 503. |
| 8.020–10.790 s | The next POST returned 202. |
| 10.790–10.863 s | GET for the original order returned 200. |

The first confirmed successful write response arrived **10.790 s** after the command
started. The probes do not establish the exact election duration. The replica set
reported **mongo3** as PRIMARY. After restart, **mongo2** rejoined as SECONDARY.
See [the crash log](https://github.com/bl00dtearz/final/pull/13/files) in PR #13
(`logs/db_failover.log`). In the separate `docker compose stop -t 0` run
(`logs/db_stop.log`), the first POST returned 202 at 0.844 s and no probe saw 503.

The [API failure demo](https://github.com/bl00dtearz/final/pull/11) exercises a different
failure. While one stateless API instance was stopped, nginx routed all eight requests
to the other instance. All 16 requests across the three phases returned 202.

## 4. Limitations and scaling plan

| Limitation now | What to do with 100× more load |
|---|---|
| One worker, `prefetch_count=1` | Run N workers (`docker compose up --scale payment-worker=N` / autoscaling on queue length). Use provider idempotency keys and renew long-running leases |
| Two API instances on one host | More instances behind a managed load balancer (ALB) or Kubernetes with HPA |
| One replica set | Sharding of `orders` by `order_id`; read replicas for status queries (`secondaryPreferred` where staleness is acceptable) |
| New RabbitMQ connection per request | Connection pool / channel per worker thread; or managed SQS |
| Client polls the status | WebSocket / webhooks / push notification from the function |
| Function emulated locally | Deploy `handler.py` to AWS Lambda with SQS/SNS trigger; reserved concurrency to protect downstream |
| MinIO single node, root credentials | S3 with IAM role, least privilege for the worker |
| No authentication of API clients | API keys / JWT at nginx or API gateway, rate limiting |

## 5. Mapping of F1–F10 to components

| # | Requirement | Where |
|---|---|---|
| F1 | REST API + contract | `api/openapi.yaml`, `api/messages.md`, contract PRs |
| F2 | Queue + separate worker, 202 + id | RabbitMQ, `services/payment_worker`, `POST /orders` → 202 |
| F3 | One command start | `docker-compose.yml` |
| F4 | External replicated store + object storage | MongoDB rs0 (3 nodes), MinIO; API and worker are stateless |
| F5 | ≥2 API instances behind nginx, `served_by` | `order-service-1/2`, `nginx/nginx.conf` |
| F6 | Failure demo + CAP | `scripts/fail_api.sh`, `scripts/fail_db.sh`, `logs/`, section 3 |
| F7 | Serverless function in the scenario | `functions/notification`, called by the worker |
| F8 | CI, ≥8 tests, packaging after green tests | `.github/workflows/ci.yml`, `tests/` |
| F9 | Security | `.env` not in git, pydantic validation, UUID check, internal-only DB, non-root Python containers |
| F10 | Documentation | `README.md`, `docs/*.md` |
