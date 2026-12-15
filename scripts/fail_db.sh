#!/usr/bin/env bash
# Failure scenario 2: stop the MongoDB primary and watch the election.
# Usage: bash scripts/fail_db.sh | tee logs/db_failover.log
set -euo pipefail
URL=${BASE_URL:-http://localhost:8080}
ORDER='{"customer_email":"demo@narxoz.kz","items":[{"product_id":"SKU-1","quantity":1,"unit_price":1000}]}'

find_primary() {
  for NODE in mongo1 mongo2 mongo3; do
    IS=$(docker compose exec -T "$NODE" mongosh --quiet --eval 'db.hello().isWritablePrimary' 2>/dev/null | tr -d '\r') || continue
    if [ "$IS" = "true" ]; then echo "$NODE"; return; fi
  done
}

members() {
  docker compose exec -T "$1" mongosh --quiet --eval \
    'rs.status().members.forEach(m => print("   " + m.name + " " + m.stateStr))' 2>/dev/null
}

PRIMARY=$(find_primary)
case "$PRIMARY" in
  mongo1|mongo2|mongo3) ;;
  *) echo "No writable primary found, aborting" >&2; exit 1 ;;
esac
echo "=== $(date '+%F %T %z') primary before failure: $PRIMARY"
BEFORE=$(members "$PRIMARY")
echo "$BEFORE"
[[ $(grep -c ' SECONDARY' <<< "$BEFORE") == 2 ]] || exit 1

post() {
  curl -sS --max-time 12 -H 'Content-Type: application/json' -d "$ORDER" "$@" "$URL/orders"
}
OLD_ID=$(post -f | sed -n 's/.*"order_id":"\([^"]*\)".*/\1/p')
[[ -n "$OLD_ID" ]] || exit 1
echo "order created before failure: $OLD_ID"

# Simulate sudden failure on a disposable local stack, without a graceful handoff.
restore() { docker compose start "$PRIMARY" >&2; }
trap restore EXIT
echo "=== docker compose kill -s SIGKILL $PRIMARY"
START=$(date +%s%3N)
elapsed() { echo "$(( $(date +%s%3N) - START ))"; }
docker compose kill -s SIGKILL "$PRIMARY" >&2
echo "kill completed at +$(elapsed) ms"
FIRST_OK=""
for i in {1..30}; do
  T=$(elapsed)
  POST=$(post -o /dev/null -w '%{http_code}' || true)
  END_POST=$(elapsed)
  GET=$(curl --max-time 12 -sS -o /dev/null -w '%{http_code}' "$URL/orders/$OLD_ID" || true)
  echo "+$T..$END_POST ms POST /orders -> $POST   +$END_POST..$(elapsed) ms GET /orders/{id} -> $GET"
  if [[ "$POST" == 202 && -z "$FIRST_OK" ]]; then FIRST_OK=$END_POST; fi
  if [[ "$GET" == 200 && "$POST" == 202 ]] && (( END_POST - FIRST_OK >= 3000 )); then break; fi
  sleep 1
done
[[ -n "$FIRST_OK" && "$GET" == 200 && "$POST" == 202 ]]
NEW_PRIMARY=$(find_primary)
[[ -n "$NEW_PRIMARY" && "$NEW_PRIMARY" != "$PRIMARY" ]]
echo "=== first observed HTTP 202 at +$FIRST_OK ms, new primary: $NEW_PRIMARY"
members "$NEW_PRIMARY"
echo "=== restarting $PRIMARY"
restore
trap - EXIT
for i in {1..30}; do
  AFTER=$(members "$NEW_PRIMARY")
  if grep -q "$PRIMARY:27017 SECONDARY" <<< "$AFTER"; then
    echo "$AFTER"
    echo "=== $PRIMARY rejoined as SECONDARY"
    exit 0
  fi
  sleep 2
done
echo "$AFTER"
exit 1
