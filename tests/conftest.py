"""Makes the service packages importable in tests:
services/order_service, services/payment_worker and functions/notification."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "services"))
sys.path.insert(0, os.path.join(ROOT, "functions"))
