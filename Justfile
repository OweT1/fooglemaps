docker-up:
  docker compose up -d

docker-down:
  docker compose down -v

docker-db-it:
  docker exec -it fooglemaps-db psql -U fooglemaps

backend-sync:
  cd backend && uv sync --all-extras

backend:
  just backend-fooglemaps

backend-fooglemaps:
  cd backend && just backend-sync && uv run alembic upgrade head && uv run uvicorn fooglemaps.main:app --reload --port 8000

backend-telepromos:
  cd backend && just backend-sync && uv run alembic upgrade head && uv run uvicorn telepromos.main:app --reload --port 8001

frontend:
  cd frontend/fooglemaps && npm install && npm run dev

frontend-telepromos:
  cd frontend/telepromos && npm install && npm run dev

miniapp: frontend-telepromos

# Deployment
fly-deploy:
  flyctl deploy -a telepromos -c fly.toml --remote-only