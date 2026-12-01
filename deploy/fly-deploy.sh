#!/usr/bin/env bash
# Deploy TelePromos to Fly.io.
#
# Prerequisites:
#   - flyctl installed and logged in: https://fly.io/docs/flyctl/install/
#   - a Fly Postgres cluster (or external Postgres/PostGIS DB) reachable from the app
#   - secrets ready (see below)
#
# Usage:
#   ./deploy/fly-deploy.sh            # create app if needed, set secrets prompt, deploy
#   ./deploy/fly-deploy.sh --no-create
#
# This script is idempotent where possible; review before running in production.

set -euo pipefail

APP_NAME="${FLY_APP:-telepromos}"
REGION="${FLY_REGION:-sin}"
CREATE_APP=1

for arg in "$@"; do
  case "$arg" in
    --no-create) CREATE_APP=0 ;;
    *) echo "Unknown arg: $arg" >&2; exit 1 ;;
  esac
done

command -v flyctl >/dev/null 2>&1 || { echo "flyctl not found. Install: https://fly.io/docs/flyctl/install/" >&2; exit 1; }

if [ "$CREATE_APP" = "1" ]; then
  if ! flyctl apps list --json 2>/dev/null | grep -q "\"$APP_NAME\""; then
    echo "==> Creating Fly app: $APP_NAME"
    flyctl apps create "$APP_NAME"
  else
    echo "==> Fly app exists: $APP_NAME"
  fi
fi

echo ""
echo "==> Required secrets (set with: flyctl secrets set KEY=VALUE -a $APP_NAME)"
echo "  POSTGRES_USER, POSTGRES_PASSWORD, POSTGRES_DB, POSTGRES_HOST (or POSTGRES_URL)"
echo "  TELEGRAM_BOT_TOKEN, TELEGRAM_BOT_USERNAME, TELEGRAM_WEBHOOK_SECRET"
echo "  TELEGRAM_APP_URL=https://$APP_NAME.fly.dev"
echo "  TELEPROMOS_CORS_ORIGIN=https://$APP_NAME.fly.dev"
echo "  INSTAGRAM_DEAL_CREATORS, OPENROUTER_API_KEY"
echo "  Optional: GOOGLE_MAPS_API_KEY, INSTAGRAM_SESSION_COOKIE/USERNAME/PASSWORD"
echo ""
read -r -p "Set secrets now interactively? [y/N] " ans
if [[ "${ans:-}" =~ ^[Yy]$ ]]; then
  read -r -p "POSTGRES_URL (or blank to use POSTGRES_* parts): " POSTGRES_URL
  read -r -p "POSTGRES_HOST (if no POSTGRES_URL): " POSTGRES_HOST
  read -r -p "POSTGRES_DB: " POSTGRES_DB
  read -r -p "POSTGRES_USER: " POSTGRES_USER
  read -r -s -p "POSTGRES_PASSWORD: " POSTGRES_PASSWORD; echo
  read -r -p "TELEGRAM_BOT_TOKEN: " TELEGRAM_BOT_TOKEN
  read -r -p "TELEGRAM_BOT_USERNAME: " TELEGRAM_BOT_USERNAME
  read -r -p "TELEGRAM_WEBHOOK_SECRET: " TELEGRAM_WEBHOOK_SECRET
  read -r -p "INSTAGRAM_DEAL_CREATORS (comma-separated): " INSTAGRAM_DEAL_CREATORS
  read -r -p "OPENROUTER_API_KEY: " OPENROUTER_API_KEY

  secret_args=(
    "TELEGRAM_BOT_TOKEN=$TELEGRAM_BOT_TOKEN"
    "TELEGRAM_BOT_USERNAME=$TELEGRAM_BOT_USERNAME"
    "TELEGRAM_WEBHOOK_SECRET=$TELEGRAM_WEBHOOK_SECRET"
    "TELEGRAM_APP_URL=https://$APP_NAME.fly.dev"
    "TELEPROMOS_CORS_ORIGIN=https://$APP_NAME.fly.dev"
    "INSTAGRAM_DEAL_CREATORS=$INSTAGRAM_DEAL_CREATORS"
    "OPENROUTER_API_KEY=$OPENROUTER_API_KEY"
  )
  if [ -n "${POSTGRES_URL:-}" ]; then
    secret_args+=("POSTGRES_URL=$POSTGRES_URL")
  else
    secret_args+=(
      "POSTGRES_HOST=$POSTGRES_HOST"
      "POSTGRES_DB=$POSTGRES_DB"
      "POSTGRES_USER=$POSTGRES_USER"
      "POSTGRES_PASSWORD=$POSTGRES_PASSWORD"
    )
  fi
  flyctl secrets set "${secret_args[@]}" -a "$APP_NAME"
fi

echo "==> Deploying $APP_NAME to $REGION"
flyctl deploy -a "$APP_NAME" -c fly.toml --remote-only

echo "==> Running migrations"
flyctl ssh console -a "$APP_NAME" -C "sh -lc 'cd /app/backend && uv run alembic upgrade head'"

echo "==> Done. Check: https://$APP_NAME.fly.dev/health"
