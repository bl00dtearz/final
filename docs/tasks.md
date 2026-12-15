# Roles and Tasks

## Roles

| Member | GitHub | Role |
|---|---|---|
| **A** — Rakhat Musagaliev | @bl00dtearz | API, queue producer, nginx, CI, README |
| **B** — Denis Essaulov | @Toory28d | worker, storage (MongoDB, MinIO), serverless function, architecture |

Rules: every change goes through a pull request reviewed by the other member;
a task is `done` only when its PR is merged and CI is green.
Priority: P1 — blocks other tasks, P2 — required, P3 — documentation / polishing.

## Task board

| # | Task | Owner | Expected result | Priority | Depends on | Due | Status | Link |
|---|---|---|---|---|---|---|---|---|
| 1 | Roles and task board | A | this file merged, reviewed by B | P1 | — | 11.12 | done | PR #1 |
| 2 | REST contract | A | `api/openapi.yaml` v1.0: methods, fields, errors 400/404/422/503, timeouts; approved by B | P1 | 1 | 11.12 | done | PR #2 |
| 3 | Message contract | B | `api/messages.md` v1.0: queue, fields, ack/retry/DLQ rules, function event; approved by A | P1 | 1 | 11.12 | done | PR #5 |
| 4 | MongoDB replica set + MinIO | B | 3-node rs0 starts with compose, primary elected automatically; MinIO healthy | P1 | 3 | 12.12 | done | PR #6 |
| 5 | order-service | A | POST 202 + id, GET status, validation, 503 on storage/queue failure, `served_by`; ≥8 unit tests | P1 | 2 | 12.12 | done | PR #3 |
| 6 | CI: unit tests + packaging | A | GitHub Actions on every push; images built only after green tests | P1 | 5 | 12.12 | done | PR #4 |
| 7 | RabbitMQ + nginx + 2 API instances | A | requests alternate between 2 instances (`served_by`); queue durable | P1 | 4, 5 | 12.12 | done | PR #7 |
| 8 | notification function | B | `handler(event, context)` + Lambda emulation; validation; cold start flag; tests | P2 | 3 | 12.12 | done | PR #8 |
| 9 | payment-worker | B | ack after save, idempotent claim, DLQ, receipt to MinIO, function call; tests | P1 | 3, 4, 8 | 12.12 | done | PR #9 |
| 10 | CI integration test | A | full stack in CI, end-to-end test through nginx green | P2 | 7, 9 | 13.12 | done | PR #10 |
| 11 | Failure scenario 1: API instance | A | `scripts/fail_api.sh`, `logs/api_failure.log`, explanation | P2 | 7 | 14.12 | done | PR #11 |
| 12 | Failure scenario 2: primary DB node | B | `scripts/fail_db.sh`, `logs/db_failover.log`, timeline + CAP | P2 | 4, 7 | 14.12 | done | PR #13 |
| 13 | Architecture document | B | `docs/architecture.md`: diagram, decisions, CAP, scaling, F1–F10 | P3 | 9 | 15.12 | done | PR #14 |
| 14 | README | A | start/stop, check scenario, roles, AI usage | P3 | 10 | 15.12 | done | PR #12 |
| 15 | Integration log | A + B | an entry for every joint check | P2 | — | ongoing | done | PR #7, #9, #11, #13 |
| 16 | Presentation | A + B | `docs/presentation.pdf`, slides of both parts | P3 | 11, 12 | 15.12 | done | PR #15 |
| 17 | Rehearsal from a clean clone | A + B | stack starts by README in < 10 min, demo timed | P2 | 14 | 15.12 | planned 17.12 | — |
| 18 | Release | A | tag `v1.0-final`, ZIP `Musagaliev_Essaulov_Final.zip` submitted | P1 | all | 16.12 | in progress | tag v1.0-final |

## Changes of the plan

| Date | Change | Reason | Agreed in |
|---|---|---|---|
| 15.12 | Tasks 4–10 moved by 2–3 days | contract PRs were approved later than planned (14–15.12) | PR #1–#6 discussion |
| 15.12 | GHCR image names prefixed with `final-` | first package run on main failed with `denied` | PR #7 |
| 15.12 | MinIO image `minio/minio` → `bitnamilegacy/minio` (task 4 component, changed by A during integration) | image removed from Docker Hub, stack did not start | PR #7, approved by B |
| 16.12 | `fail_db.sh` kills the primary instead of a graceful stop | graceful stop hid the outage (no 503) | PR #13 |

## Meeting notes

| Date | Participants | Decisions |
|---|---|---|
| 11.12 | A, B | Roles fixed as above; contract first (tasks 2–3), then code; branch protection: PR + 1 approval + green CI |
| 15.12 | A, B | Contracts and API merged; MinIO image replaced (Docker Hub); order of the remaining PRs: #7 → function → worker → CI integration |
| 16.12 | A, B | End-to-end works (PAID / PAYMENT_FAILED); remaining: failure scenarios, architecture, README, presentation, tag v1.0-final |
