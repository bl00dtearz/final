"""Simulated payment gateway.

No real card data is used. Rule: an order up to PAYMENT_LIMIT is paid,
a bigger one is declined. The rule is deterministic so that tests and the demo
can show both outcomes. A real gateway would receive order_id as an
idempotency key, so a repeated charge for the same order is not taken twice.
"""
import os
import time

PAYMENT_LIMIT = float(os.getenv("PAYMENT_LIMIT", "50000"))


def charge(order_id: str, amount: float, delay: float = 0.0) -> bool:
    if delay:
        time.sleep(delay)  # long-running work: this is why the queue is needed
    return amount <= PAYMENT_LIMIT
