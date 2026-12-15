"""Local training emulation of the AWS Lambda runtime.

POST /invoke with the event as JSON body -> handler(event, context) -> JSON result.
This is the only file that would not be needed in real AWS Lambda.
"""
import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .handler import EventError, handler

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [notification-function] %(message)s")
log = logging.getLogger("notification-function")

app = FastAPI(title="notification-function (Lambda emulation)")


class LambdaContext:
    """Small subset of the real Lambda context object."""

    def __init__(self):
        self.aws_request_id = str(uuid.uuid4())
        self.function_name = "notification"
        self.memory_limit_in_mb = 128


@app.post("/invoke")
async def invoke(request: Request):
    started = time.perf_counter()
    try:
        event = await request.json()
    except ValueError:
        return JSONResponse(status_code=400, content={"detail": "body must be JSON"})
    context = LambdaContext()
    try:
        result = handler(event, context)
    except EventError as exc:
        log.warning("bad event, request_id=%s: %s", context.aws_request_id, exc)
        return JSONResponse(status_code=400, content={"detail": str(exc)})
    duration_ms = (time.perf_counter() - started) * 1000
    log.info("REPORT RequestId: %s Duration: %.1f ms ColdStart: %s",
             context.aws_request_id, duration_ms, result["cold_start"])
    return result


@app.get("/health")
def health():
    return {"status": "ok"}
