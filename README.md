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

Fill in the values in `.env` — see `.env.example` for all required keys.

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
When deployed, the app points the bot webhook at `https://<domain>/telegram/webhook`
and sets the Mini App chat-menu button on startup (see `sync_telegram_bot`).

The stack runs on any Docker host; the intended free setup is an
**Oracle Cloud Always Free VM** (`docker-compose.deploy.yml`: PostGIS + app +
Caddy auto-HTTPS), deployed from CI with **GitHub Actions**.

Prerequisites: an [Oracle Cloud Always Free](https://www.oracle.com/cloud/free/)
VM (ARM, any region), a DNS name pointing at its public IP (a free duckdns.org
subdomain works — Telegram requires HTTPS), and a
[BotFather Mini App](https://core.telegram.org/bots/webapps) registration.

### 1. One-time VM setup

```bash
# On the VM: clone the repo and create the production env
git clone <this-repo> ~/fooglemaps && cd ~/fooglemaps
cp .env.example .env   # fill POSTGRES_*, TELEGRAM_*, OPENROUTER_API_KEY,
                       # INSTAGRAM_DEAL_CREATORS, TELEPROMOS_DOMAIN=<your-dns>
# Expose the stack (PostGIS stays internal; only 80/443 are public)
docker compose -f docker-compose.deploy.yml up -d --build
# Apply migrations
docker compose -f docker-compose.deploy.yml exec telepromos uv run alembic upgrade head
```

`deploy/cloud-init.sh` automates the base setup (installs Docker, clones the
repo, seeds `.env`) — paste it into Oracle Cloud's **Add cloud-init** field when
creating the instance, or run it over SSH. After it finishes, edit
`~/fooglemaps/.env` (secrets + `TELEPROMOS_DOMAIN`), then run the two
`docker compose` commands above.

### 2. GitHub Actions deploy

Set these repository secrets, then push (the workflow runs on every push):

| Secret | Value |
| ------ | ----- |
| `ORACLE_HOST` | VM public IP or DNS name |
| `ORACLE_USER` | SSH user (defaults to `ubuntu` if unset) |
| `ORACLE_SSH_KEY` | Private SSH key able to log into the VM |

Pushing to `main` (or `master`/`refactor/add-new-project`) then does
`git pull && docker compose -f docker-compose.deploy.yml up -d --build`
over SSH. To also run the deals-ingestion cron from CI every 30 minutes
(as a backup to the in-app loop), set the repository *variable*
`TELEPROMOS_APP_URL=https://<your-domain>` (see
`.github/workflows/telepromos-ingest.yml`).

The FoogleMaps web app stays local-only for now; a `/fooglemaps/` gateway
mount can be added later if you want it public.
