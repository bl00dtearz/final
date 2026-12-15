"""Adapters of payment-worker to external systems: MongoDB, MinIO (S3) and the function."""
import json
import time
from datetime import datetime, timedelta, timezone

import boto3
import requests
from botocore.exceptions import BotoCoreError, ClientError
from pymongo import MongoClient, ReturnDocument
from pymongo.errors import PyMongoError

LOCK_SECONDS = 30  # lease of an order in PROCESSING state


class TemporaryError(Exception):
    """A dependency is temporarily unavailable: the message must be retried."""


def _now():
    return datetime.now(timezone.utc)


class MongoOrderStore:
    def __init__(self, uri: str):
        self.client = MongoClient(uri, serverSelectionTimeoutMS=3000, w="majority", wtimeoutMS=5000)
        self.orders = self.client["orders_db"]["orders"]

    def claim(self, order_id: str):
        """Atomically PENDING -> PROCESSING. Returns the order or None if it cannot be claimed.

        find_one_and_update is atomic in MongoDB, so two workers can never both
        claim the same order. An expired lease (crashed worker) can be claimed again.
        """
        now = _now()
        try:
            return self.orders.find_one_and_update(
                {
                    "_id": order_id,
                    "$or": [
                        {"status": "PENDING"},
                        {"status": "PROCESSING", "lock_until": {"$lt": now.isoformat()}},
                    ],
                },
                {"$set": {
                    "status": "PROCESSING",
                    "lock_until": (now + timedelta(seconds=LOCK_SECONDS)).isoformat(),
                    "updated_at": now.isoformat(),
                }},
                return_document=ReturnDocument.AFTER,
            )
        except PyMongoError as exc:
            raise TemporaryError(str(exc)) from exc

    def get(self, order_id: str):
        try:
            return self.orders.find_one({"_id": order_id})
        except PyMongoError as exc:
            raise TemporaryError(str(exc)) from exc

    def finish(self, order_id: str, status: str, receipt_key):
        self._update(order_id, {"status": status, "receipt_key": receipt_key, "lock_until": None})

    def set_notification(self, order_id: str, value: str):
        self._update(order_id, {"notification": value})

    def _update(self, order_id: str, fields: dict):
        fields["updated_at"] = _now().isoformat()
        try:
            self.orders.update_one({"_id": order_id}, {"$set": fields})
        except PyMongoError as exc:
            raise TemporaryError(str(exc)) from exc


class S3ReceiptStorage:
    """Works with MinIO locally and with AWS S3 without code changes (only endpoint differs)."""

    def __init__(self, endpoint: str, access_key: str, secret_key: str, bucket: str = "receipts"):
        self.bucket = bucket
        self.s3 = boto3.client(
            "s3",
            endpoint_url=endpoint,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name="us-east-1",
        )

    def ensure_bucket(self):
        try:
            self.s3.head_bucket(Bucket=self.bucket)
        except ClientError:
            self.s3.create_bucket(Bucket=self.bucket)

    def put_receipt(self, order_id: str, data: dict) -> str:
        key = f"receipts/{order_id}.json"
        body = dict(data, paid_at=_now().isoformat())
        try:
            # Same key for the same order: a retry overwrites, it does not duplicate.
            self.s3.put_object(Bucket=self.bucket, Key=key, Body=json.dumps(body).encode(),
                               ContentType="application/json")
        except (BotoCoreError, ClientError) as exc:
            raise TemporaryError(str(exc)) from exc
        return key


class FunctionNotifier:
    """Invokes the notification function (Lambda emulation) over HTTP."""

    def __init__(self, url: str, attempts: int = 3, timeout: float = 5.0):
        self.url = url
        self.attempts = attempts
        self.timeout = timeout

    def notify(self, event: dict) -> dict:
        last_error = None
        for attempt in range(1, self.attempts + 1):
            try:
                response = requests.post(self.url, json=event, timeout=self.timeout)
                response.raise_for_status()
                return response.json()
            except requests.RequestException as exc:
                last_error = exc
                time.sleep(1)
        raise RuntimeError(f"function failed after {self.attempts} attempts: {last_error}")
