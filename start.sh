#!/usr/bin/env bash
# Runs the API and the website together. The website is the only thing exposed;
# it proxies /api to the API on the loopback inside the container.
set -e

cd /app/backend
python -m uvicorn main:app --host 127.0.0.1 --port 8000 &
API_PID=$!

# Wait for the API to finish creating its schema and seeding before serving.
for _ in $(seq 1 120); do
  if curl -sf http://127.0.0.1:8000/health > /dev/null 2>&1; then break; fi
  sleep 1
done

cd /app/frontend
exec npx next start -p "${PORT:-3000}" -H 0.0.0.0
