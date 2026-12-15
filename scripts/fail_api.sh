#!/usr/bin/env bash
# Failure scenario 1: stop one API instance; nginx keeps serving through the other one.
# Usage: bash scripts/fail_api.sh | tee logs/api_failure.log
URL=${BASE_URL:-http://localhost:8080}
ORDER='{"customer_email":"demo@narxoz.kz","items":[{"product_id":"SKU-1","quantity":1,"unit_price":1000}]}'
OK=0; FAIL=0

send() {
  for i in $(seq 1 "$1"); do
    CODE=$(curl -s -o /tmp/resp.json -w '%{http_code}' -X POST "$URL/orders" -H 'Content-Type: application/json' -d "$ORDER")
    BY=$(grep -o '"served_by":"[^"]*"' /tmp/resp.json | cut -d'"' -f4)
    echo "$(date +%T.%3N) POST /orders -> $CODE served_by=$BY"
    if [ "$CODE" = "202" ]; then OK=$((OK + 1)); else FAIL=$((FAIL + 1)); fi
  done
}

echo "=== $(date '+%F %T') step 1: both instances are running"
send 4
echo "=== $(date '+%F %T') step 2: docker compose stop order-service-1"
docker compose stop order-service-1
send 8
echo "=== $(date '+%F %T') step 3: docker compose start order-service-1"
docker compose start order-service-1
sleep 10
send 4
echo "=== result: $OK accepted (202), $FAIL failed"
