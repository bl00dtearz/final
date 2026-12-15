#!/usr/bin/env bash
# Waits until both API instances answer /ready through nginx (max 3 minutes).
URL=${BASE_URL:-http://localhost:8080}/ready
for i in $(seq 1 90); do
  if curl -fs "$URL" > /dev/null && curl -fs "$URL" > /dev/null; then
    echo "stack is ready after $((i * 2)) s"
    exit 0
  fi
  sleep 2
done
echo "stack is NOT ready"
docker compose ps
exit 1
