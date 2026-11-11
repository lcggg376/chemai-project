#!/bin/sh
set -eu

# Fail before migration when the production signing secret is missing/invalid.
python -c 'from app.auth import AuthSettings; AuthSettings.from_env()'
# Existing volumes must be stopped and backed up before starting a new image.
python -m alembic upgrade head
# SQLite, background schedulers and model budgets belong to this one process.
exec python -m uvicorn main:app --host 0.0.0.0 --port 8000 --workers 1
