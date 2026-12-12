#!/bin/sh
set -e

echo "Running database migrations..."
alembic upgrade head

echo "Starting API server..."
uvicorn app.api.main:app --host 0.0.0.0 --port "${PORT:-8000}"
