#!/usr/bin/env bash
# End-to-end demo: create an order through nginx and watch its status change.
# Usage: bash scripts/demo_order.sh [unit_price]    (price > 50000 -> payment declined)
URL=${BASE_URL:-http://localhost:8080}
PRICE=${1:-1500}
BODY="{\"customer_email\":\"demo@narxoz.kz\",\"items\":[{\"product_id\":\"SKU-001\",\"quantity\":2,\"unit_price\":$PRICE}]}"

echo "POST $URL/orders"
RESPONSE=$(curl -s -X POST "$URL/orders" -H 'Content-Type: application/json' -d "$BODY")
echo "$RESPONSE"
ORDER_ID=$(echo "$RESPONSE" | python3 -c 'import sys, json; print(json.load(sys.stdin)["order_id"])')

for i in $(seq 1 15); do
  STATUS=$(curl -s "$URL/orders/$ORDER_ID")
  echo "$(date +%T) $(echo "$STATUS" | python3 -c 'import sys, json; d=json.load(sys.stdin); print(d["status"], "notification=" + str(d.get("notification")), "served_by=" + d["served_by"])')"
  case "$STATUS" in *'"notification":"'*) break ;; esac
  sleep 1
done
echo
echo "Final order:"
curl -s "$URL/orders/$ORDER_ID" | python3 -m json.tool
