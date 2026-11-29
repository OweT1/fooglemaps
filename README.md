## Prerequisites

- Node.js >= 18
- Python >= 3.10
- [uv](https://docs.astral.sh/uv/) (Python package manager)
- [just](https://just.systems/man/en/) (command runner)
- Docker (for the PostgreSQL database)

## Setup

### 1. Environment variables

```bash
cp .env.example .env
```

Fill in `.env` - it’s a single file with sections for shared, FoogleMaps, and TelePromos values.

| Variable                                                | How to get it                                                                                                                                                                                                                     |
| ------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GOOGLE_MAPS_API_KEY`                                   | [Google Cloud Console](https://console.cloud.google.com) → APIs & Services → Credentials → Create Credentials → API Key. Enable the Maps JavaScript API and Places API.                                                           |
| `GOOGLE_MAPS_MAP_ID`                                    | [Google Cloud Console](https://console.cloud.google.com) → Map Management → Create Map ID (or use an existing one). Must be associated with the API key above.                                                                    |
| `GOOGLE_OAUTH_CLIENT_ID` / `GOOGLE_OAUTH_CLIENT_SECRET` | [Google Cloud Console](https://console.cloud.google.com) → APIs & Services → Credentials → Create Credentials → OAuth 2.0 Client ID (Web application). Add `http://localhost:8000/api/auth/callback` to Authorized redirect URIs. |
| `POSTGRES_PASSWORD`                                     | Pick any password. If you change this you must also update `docker-compose.yml`.                                                                                                                                                  |
| `POSTGRES_URL`                                          | Leave blank — it's auto-built from the other `POSTGRES_*` vars.                                                                                                                                                                   |
| `INSTAGRAM_SESSION_ID`                                  | Log into Instagram in your browser, open DevTools → Application → Cookies → `sessionid`.                                                                                                                                          |
| `OPENROUTER_API_KEY`                                    | [OpenRouter](https://openrouter.ai/keys) → Create API key.                                                                                                                                                                        |

### 2. Database

```bash
just docker-up
```

This starts a PostgreSQL 16 container on port 5432.

### 3. Running the app

FoogleMaps and TelePromos each need **their own backend + frontend terminal pair**.

#### FoogleMaps

```bash
just backend          # Term 1 — API at http://localhost:8000
just frontend         # Term 2 — app at http://localhost:5173
```

#### TelePromos

```bash
just backend-telepromos   # Term 1 — API at http://localhost:8001
just miniapp              # Term 2 — Mini App dev server at http://localhost:5174
```

Browse the Mini App in a normal browser with `http://localhost:5174/#/deals?dev=1`
(fixture data, no Telegram needed). Inside Telegram, the init data is attached
to every API request automatically.

## Project structure

```
fooglemaps/
├── backend/                  # Python monorepo (uv project)
│   ├── commons/              # Shared code between apps
│   │   ├── settings.py       # Base pydantic-settings (reads repo-root .env)
│   │   ├── db/               # Async engine, session factory, Base, get_db_session
│   │   ├── instagram/        # instagrapi / direct Instagram clients
│   │   ├── geocoder.py       # Google Geocoding (httpx)
│   │   ├── llm.py            # OpenRouter client factory
│   │   └── logger.py         # Loguru setup
│   ├── fooglemaps/           # FoogleMaps FastAPI app
│   │   ├── main.py           # app, lifespan (ingestion loop), CORS, routers
│   │   ├── deps.py           # verify_google_token
│   │   ├── schemas.py        # Pydantic response models
│   │   ├── models/           # SQLAlchemy ORM models
│   │   ├── routers/          # auth, settings, posts, creators, places, cuisines
│   │   └── services/         # ingestor, extractor, cuisines
│   ├── telepromos/           # TelePromos FastAPI app (Telegram Mini App backend)
│   │   ├── main.py           # app, lifespan (ingestion + webhook sync), CORS, routers
│   │   ├── schemas.py        # Deal + GeoJSON response models
│   │   ├── models/           # deal_sources, deal_posts, deals, telegram_users
│   │   ├── bot.py            # WebApp launcher + /start deep-link handling
│   │   ├── notifier.py       # batched/rate-limited deal notifications
│   │   ├── telegram_auth.py  # initData HMAC validation + current-user dependency
│   │   ├── services/         # deals extractor (LLM) + ingestor
│   │   └── routers/          # deals, refresh, me, telegram (webhook)
│   ├── alembic/              # Database migrations
│   ├── pyproject.toml
│   └── alembic.ini
├── frontend/
│   ├── fooglemaps/           # React + Vite web app (src/, index.html, configs)
│   └── telepromos/           # Telegram Mini App (React + Vite + Leaflet)
├── Dockerfile               # TelePromos production image (frontend + backend)
├── docker-compose.yml       # PostgreSQL + PostGIS service (dev)
├── docker-compose.deploy.yml# Full production stack (PostGIS + app + Caddy HTTPS)
├── deploy/                  # Caddyfile for the reverse proxy
└── .env.example
```

## Useful commands

| Command                                                | Description                   |
| ------------------------------------------------------ | ----------------------------- |
| `docker compose up -d`                                 | Start PostgreSQL              |
| `docker compose down`                                  | Stop PostgreSQL               |
| `cd backend && uv run alembic upgrade head`            | Apply migrations              |
| `cd backend && uv run alembic revision --autogenerate -m "desc"` | Generate a migration  |
| `cd backend && uv run alembic downgrade -1`            | Rollback last migration       |
| `cd backend && uv run uvicorn fooglemaps.main:app --reload` | Start FoogleMaps backend dev server |
| `cd backend && uv run uvicorn telepromos.main:app --reload --port 8001` | Start TelePromos backend dev server |
| `cd frontend/fooglemaps && npm run dev`                | Start frontend dev server     |
| `cd frontend/fooglemaps && npm run build`              | Build frontend for production |

## Deploying TelePromos

TelePromos ships in one image: the Node build of the Mini App plus the FastAPI
backend, which serves the built `dist/` at `/` and the API/webhook on `/api/*`.
On startup it syncs the Telegram webhook to `TELEGRAM_APP_URL/telegram/webhook`
and sets the Mini App chat-menu button (see `sync_telegram_bot`).

### Option A: Fly.io (recommended quick deploy)

Uses the existing `Dockerfile` and `fly.toml`. You need a Postgres/PostGIS
database reachable from Fly (e.g. Fly Postgres with PostGIS enabled, or an
external managed Postgres).

```bash
# 1) Install flyctl and log in
# 2) Run the guided deploy script
./deploy/fly-deploy.sh
```

Or manually:

```bash
flyctl apps create telepromos
flyctl secrets set -a telepromos \
  POSTGRES_URL="postgresql+asyncpg://USER:PASSWORD@HOST:5432/DB" \
  TELEGRAM_BOT_TOKEN="..." \
  TELEGRAM_WEBHOOK_SECRET="..." \
  TELEGRAM_APP_URL="https://telepromos.fly.dev" \
  TELEPROMOS_CORS_ORIGIN="https://telepromos.fly.dev" \
  INSTAGRAM_DEAL_CREATORS="creator1,creator2" \
  OPENROUTER_API_KEY="..."
flyctl deploy -a telepromos -c fly.toml --remote-only
```

`fly.toml` runs `alembic upgrade head` as a release command. Verify with
`https://telepromos.fly.dev/health`.

For CI deploys, add `FLY_API_TOKEN` repo secret and use
`.github/workflows/telepromos-fly-deploy.yml` (push to main/master or manual
dispatch). Optional repo variable: `FLY_APP`.

### Option B: Oracle Cloud Always Free VM (Docker Compose)

The full stack (`docker-compose.deploy.yml`: PostGIS + app + Caddy auto-HTTPS)
runs on any Docker host.

```bash
# On the VM
git clone <this-repo> ~/fooglemaps && cd ~/fooglemaps
cp .env.example .env
# fill .env (POSTGRES_*, TELEGRAM_*, OPENROUTER_API_KEY,
# INSTAGRAM_DEAL_CREATORS, TELEPROMOS_DOMAIN=<your-dns>)
docker compose -f docker-compose.deploy.yml up -d --build
docker compose -f docker-compose.deploy.yml exec telepromos uv run alembic upgrade head
```

`deploy/cloud-init.sh` automates base VM setup (Docker install, clone, seed
`.env`). GitHub Actions deploy for this path:
`.github/workflows/telepromos-deploy.yml` with secrets `ORACLE_HOST`,
`ORACLE_USER`, `ORACLE_SSH_KEY`.

The FoogleMaps web app stays local-only for now.
