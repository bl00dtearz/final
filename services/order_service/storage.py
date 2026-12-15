"""MongoDB access for order-service.

The connection string points to the 3-node replica set (rs0). Writes use
w=majority: a write is confirmed only when 2 of 3 nodes have it, so it survives
the loss of the primary. Reads go to the primary (strong consistency).
"""
from datetime import datetime, timezone

from pymongo import MongoClient
from pymongo.errors import PyMongoError


class StorageError(Exception):
    """MongoDB is unavailable (no primary, network error, timeout)."""


class MongoOrderRepository:
    def __init__(self, uri: str):
        # 3 s timeout: during a primary election the client fails fast and the API returns 503.
        self.client = MongoClient(uri, serverSelectionTimeoutMS=3000, w="majority", wtimeoutMS=5000)
        self.orders = self.client["orders_db"]["orders"]

    def insert(self, doc: dict) -> None:
        try:
            self.orders.insert_one(doc)
        except PyMongoError as exc:
            raise StorageError(str(exc)) from exc

    def get(self, order_id: str):
        try:
            return self.orders.find_one({"_id": order_id})
        except PyMongoError as exc:
            raise StorageError(str(exc)) from exc

    def set_status(self, order_id: str, status: str) -> None:
        try:
            self.orders.update_one(
                {"_id": order_id},
                {"$set": {"status": status, "updated_at": datetime.now(timezone.utc).isoformat()}},
            )
        except PyMongoError as exc:
            raise StorageError(str(exc)) from exc

    def ping(self) -> None:
        try:
            self.client.admin.command("ping")
        except PyMongoError as exc:
            raise StorageError(str(exc)) from exc
