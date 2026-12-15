# Integration Log

Each entry: a joint check of components, who took part, what went wrong, how it was fixed and verified.
Add an entry **every time** components are connected or checked together, even if nothing broke.

| Date | Components | Members | Problem found | Fix and check |
|---|---|---|---|---|
| 15.12 | Codespaces dev container | A | Codespace started in recovery mode: the docker-in-docker feature cannot be installed on `devcontainers/python:3.12` (now Debian trixie), the bookworm variant failed on an unsigned yarn repository | switched `.devcontainer` to the default `devcontainers/universal:2` image, which has Docker built in |
| 15.12 | docker compose: MongoDB rs0 + MinIO (PR #6) + RabbitMQ, 2 × order-service, nginx | A | `docker compose up` failed: `pull access denied for minio/minio` — MinIO stopped publishing images to Docker Hub | replaced with `bitnamilegacy/minio` (same server, same env vars), healthcheck via `/minio/health/live`; verified on a GitHub Actions runner: 9 containers healthy, rs0 = 1 PRIMARY + 2 SECONDARY, MinIO 200 |
| 15.12 | nginx → order-service ×2 → MongoDB, RabbitMQ | A | none | `served_by` alternates 1/2/1/2; POST → 202 + PENDING, GET reads it from the other instance; bad id → 400, bad order → 422; `orders.created` holds 1 durable message (worker not merged yet) |
| 16.12 | MongoDB rs0, both API replicas, nginx | B (isolated Docker) | No 503 observed with Compose stop, so repeated with SIGKILL to simulate a crash | After mongo2 failed, POST and GET returned 503. First successful POST response at +10.790 s, then GET 200. Verified mongo3 PRIMARY and restarted mongo2 SECONDARY. See logs/db_failover.log and logs/db_stop.log. |
| 16.12 | nginx, both API instances, RabbitMQ, payment-worker, MongoDB, MinIO, notification-function | B (local Docker) | S09 archive still used the previous MinIO image and volume path | Kept the MinIO service from #7. Both instances returned ready. Both POST requests returned 202. GET showed PAID for 3,000 KZT (verified the order ID and amount in the MinIO receipt) and PAYMENT_FAILED for 60,000 KZT (null receipt key). Both simulated notifications were SENT and the worker logged both acks. |
| 16.12 | nginx → order-service ×2 (failure scenario 1) | A | none | `scripts/fail_api.sh` on a clean GitHub Actions runner: after `docker compose stop order-service-1` all 8 requests were served by order-service-2; after `start` round robin resumed once nginx `fail_timeout` (10 s) passed. Result 16/16 accepted, 0 failed — `logs/api_failure.log` |
