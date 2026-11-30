#!/usr/bin/env bash
# cloud-init / user-data for the TelePromos deploy VM (Oracle Always Free).
#
# Paste into Oracle Cloud's "Add cloud-init" field (or run as root via SSH).
# It: installs Docker + Compose v2, clones the repo into ~/fooglemaps, and
# copies .env.example -> .env (fill in the secrets before starting the stack).
#
# After it finishes: SSH in, edit ~/fooglemaps/.env, then
#   cd ~/fooglemaps && docker compose -f docker-compose.deploy.yml up -d --build

set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/jaeseongl/fooglemaps.git}"
REPO_DIR="${REPO_DIR:-$HOME/fooglemaps}"

log() { echo "[cloud-init] $*"; }

# ---- detect package manager (Ubuntu = apt, Oracle Linux = dnf) ----
if command -v apt-get >/dev/null 2>&1; then
  PM=apt
elif command -v dnf >/dev/null 2>&1; then
  PM=dnf
else
  log "no supported package manager found (apt/dnf)"; exit 1
fi

# ---- git + curl (clone needs git; docker install needs curl) ----
log "installing base packages ($PM)"
if [ "$PM" = apt ]; then
  apt-get update -y
  apt-get install -y git curl ca-certificates
else
  dnf install -y git curl ca-certificates
fi

# ---- Docker (official get.docker.com script; installs Compose v2 plugin) ----
if ! command -v docker >/dev/null 2>&1; then
  log "installing Docker"
  curl -fsSL https://get.docker.com | sh
fi
systemctl enable --now docker

# add the default login user (ubuntu / opc) to the docker group
LOGIN_USER="${SUDO_USER:-$(logname 2>/dev/null || echo root)}"
usermod -aG docker "$LOGIN_USER" 2>/dev/null || true

# ---- clone repo ----
if [ ! -d "$REPO_DIR/.git" ]; then
  log "cloning $REPO_URL -> $REPO_DIR"
  sudo -u "$LOGIN_USER" git clone "$REPO_URL" "$REPO_DIR" 2>/dev/null \
    || git clone "$REPO_URL" "$REPO_DIR"
fi

# ---- seed env file (fill secrets manually before starting the stack) ----
if [ ! -f "$REPO_DIR/.env" ] && [ -f "$REPO_DIR/.env.example" ]; then
  cp "$REPO_DIR/.env.example" "$REPO_DIR/.env"
  log "created $REPO_DIR/.env from .env.example — EDIT IT before docker compose up"
fi

log "done. next steps:"
log "  ssh in, edit $REPO_DIR/.env (set shared + TelePromos values)"
log "  cd $REPO_DIR && docker compose -f docker-compose.deploy.yml up -d --build"
log "  docker compose -f docker-compose.deploy.yml exec telepromos uv run alembic upgrade head"