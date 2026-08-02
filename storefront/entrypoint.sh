#!/bin/sh
set -e

mkdir -p /app/data

if [ ! -f /app/data/catalog.db ]; then
  echo "[entrypoint] First boot — seeding fresh database"
  cp /app/catalog_seed/catalog.db /app/data/catalog.db
  python seed.py --fresh
else
  echo "[entrypoint] Existing database found — ensuring accounts, preserving data"
  python seed.py
fi

exec uvicorn app.main:app --host 0.0.0.0 --port 5000
