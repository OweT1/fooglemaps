#!/usr/bin/env bash
# Fly release command helper: run DB migrations before/after deploy.
# Can be used as Fly release_command if desired.
set -euo pipefail
cd /app/backend
uv run alembic upgrade head
