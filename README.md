# Distributed Order Processing Service (T2)

Final project of the course *Distributed & Cloud Computing (DCC 4441)*, Fall 2026–2027.

A user creates an order through a REST API. The API saves the order in a MongoDB
replica set and puts a message into RabbitMQ, answering `202 Accepted` at once.
A separate **payment-worker** takes the message, simulates the payment, saves a
receipt to S3-compatible object storage (MinIO) and invokes a serverless
**notification function**. Two API instances run behind **nginx**.

```
client -> nginx -> order-service x2 -> MongoDB rs0 (3 nodes)
                         |
                         v
                  RabbitMQ orders.created -> payment-worker -> MongoDB
                                                   |-> MinIO (receipt)
                                                   '-> notification-function
```

Details: [docs/architecture.md](docs/architecture.md).

## Team and roles

| Member | GitHub | Role and components |
|---|---|---|
| Rakhat Musagaliev (A) | [@bl00dtearz](https://github.com/bl00dtearz) | REST API (`order-service`), contract `api/openapi.yaml`, RabbitMQ producer, nginx and 2 API instances, CI pipeline, API tests, failure scenario 1 (API instance), README |
| Denis Essaulov (B) | [@Toory28d](https://github.com/Toory28d) | `payment-worker`, contract `api/messages.md`, MongoDB replica set, MinIO, notification function, worker and function tests, failure scenario 2 (primary DB node), `docs/architecture.md` |

Shared: `docker-compose.yml`, `docs/tasks.md`, `docs/integration_log.md`, presentation.
Tasks, owners and deadlines: [docs/tasks.md](docs/tasks.md).

## Cloud variant

**Without AWS (local equivalents):**

| AWS service | Local equivalent in this project |
|---|---|
| SQS | RabbitMQ 3.13 |
| S3 | MinIO (S3 API, same `boto3` code) |
| Lambda | `functions/notification` — `handler(event, context)` + small HTTP runtime emulation |
| DocumentDB / Atlas | MongoDB 7.0 replica set, 3 nodes |

## Dependencies

* Docker 24+ with Docker Compose v2 (or GitHub Codespaces — Docker is already there)
* 4 GB of free RAM
* For running tests without Docker: Python 3.12

## Start and stop

```bash
cp .env.example .env          # once; put your own passwords in .env
docker compose up -d --build  # start everything (first build takes 2–4 minutes)
docker compose ps             # all services "running/healthy", mongo-init "exited (0)"

docker compose down           # stop
docker compose down -v        # stop and delete all data (volumes)
```

Open ports: `8080` — API through nginx, `15672` — RabbitMQ UI, `9001` — MinIO console
(logins are in your `.env`). MongoDB and the API instances are not published to the host.

### Running in GitHub Codespaces

Code → Codespaces → *Create codespace on main*. The dev container installs the test
dependencies and creates `.env` automatically. Then run `docker compose up -d --build`.
Forwarded ports appear on the *Ports* tab.

## Step-by-step check scenario

```bash
# 1. Wait until the stack is ready
bash scripts/wait_ready.sh

# 2. Load balancing: served_by alternates between order-service-1 and order-service-2
for i in 1 2 3 4; do curl -s localhost:8080/health; echo; done

# 3. End-to-end: order -> queue -> worker -> MinIO -> function
bash scripts/demo_order.sh 1500       # status PENDING -> PROCESSING -> PAID, notification SENT
bash scripts/demo_order.sh 60000      # total > 50000 -> PAYMENT_FAILED

# 4. Validation: 422 for a bad order, 400 for a bad id, 404 for an unknown id
curl -s -X POST localhost:8080/orders -H 'Content-Type: application/json' \
     -d '{"customer_email":"bad","items":[]}'
curl -s localhost:8080/orders/not-a-uuid

# 5. Worker and function logs
docker compose logs payment-worker notification-function --tail 20

# 6. Failure scenarios (logs are saved in logs/)
bash scripts/fail_api.sh | tee logs/api_failure.log
bash scripts/fail_db.sh  | tee logs/db_failover.log   # kills the primary (crash)
```

## Tests

```bash
pip install -r requirements-dev.txt
pytest -v                    # unit tests: API, worker, function (no Docker needed)
pytest tests/integration -m integration -v   # end-to-end through nginx (stack must be running)
```

CI (`.github/workflows/ci.yml`) runs on every push: unit tests → integration tests
on the full `docker compose` stack → building and pushing images to GHCR
(only on `main` and only after green tests). Merging into `main` requires a
reviewed pull request and green CI.

## Repository structure

```
api/            openapi.yaml (REST contract), messages.md (queue and function messages)
services/       order_service (API), payment_worker (worker) — each with a Dockerfile
functions/      notification (serverless function)
mongo/          replica set initialisation
nginx/          nginx.conf
tests/          unit/ and integration/ tests
scripts/        demo and failure scenarios
logs/           logs of the failure scenarios
docs/           architecture, tasks, integration log, presentation
```

## Security

* No secrets in the repository: passwords live only in `.env` (ignored by git);
  CI uses example values inside the runner and `GITHUB_TOKEN` for the registry.
* All input is validated (pydantic): email format, 1–20 items, quantity 1–100,
  price 0–100000, `product_id` pattern, unknown fields rejected; `order_id` must be a UUID.
* The total is calculated on the server, the worker takes the amount from the database.
* MongoDB and the API instances are reachable only inside the Docker network; containers run as non-root.

## AI assistance and external components

* **AI:** Claude (Anthropic) was used to draft the initial code skeleton, tests and
  documentation templates. Every member reviewed, ran and changed the code of their
  own part and can explain it line by line.
* **External components:** FastAPI, Uvicorn, pydantic, PyMongo, pika, boto3, requests,
  pytest; Docker images `mongo:7.0`, `rabbitmq:3.13-management`, `bitnamilegacy/minio` (MinIO server; the official `minio/minio` image is no longer published),
  `nginx:1.28-alpine`, `python:3.12-slim`.
