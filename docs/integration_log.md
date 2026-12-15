# Integration Log

Each entry: a joint check of components, who took part, what went wrong, how it was fixed and verified.
Add an entry **every time** components are connected or checked together, even if nothing broke.

| Date | Components | Members | Problem found | Fix and check |
|---|---|---|---|---|
| 15.12 | Codespaces dev container | A | Codespace started in recovery mode: the docker-in-docker feature cannot be installed on `devcontainers/python:3.12` (now Debian trixie), the bookworm variant failed on an unsigned yarn repository | switched `.devcontainer` to the default `devcontainers/universal:2` image, which has Docker built in |
| 15.12 | docker compose: MongoDB rs0 + MinIO (PR #6) + RabbitMQ, 2 × order-service, nginx | A | `docker compose up` failed: `pull access denied for minio/minio` — MinIO stopped publishing images to Docker Hub | replaced with `bitnamilegacy/minio` (same server, same env vars), healthcheck via `/minio/health/live`; verified on a GitHub Actions runner: 9 containers healthy, rs0 = 1 PRIMARY + 2 SECONDARY, MinIO 200 |
| 15.12 | nginx → order-service ×2 → MongoDB, RabbitMQ | A | none | `served_by` alternates 1/2/1/2; POST → 202 + PENDING, GET reads it from the other instance; bad id → 400, bad order → 422; `orders.created` holds 1 durable message (worker not merged yet) |
