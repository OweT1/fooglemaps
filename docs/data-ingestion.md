# Data Ingestion Design

This document describes how TelePromos ingests deal data now that ingestion is
driven by a durable **job queue** rather than being processed inside the HTTP
request that triggered it.

The previous behaviour ran the entire scrape/extract/geocode pipeline inline in
the API handler (or in the cron loop). If the caller disconnected, the server
restarted, or the process was rescheduled, the run could be lost half-way. The
queue decouples *requesting* ingestion from *performing* it.

## Goals

- A manual trigger returns immediately with a queued run; it no longer depends
  on the browser/Telegram client staying connected.
- Scheduled and manual ingestion share one processing path.
- Only **one** ingestion job runs at a time.
- Runs left `RUNNING` by a crash are detected and surfaced as `STUCK`.
- Failed / partial / stuck runs can be re-queued from the admin page.
- The admin page shows the queue in near real time.

## High-level architecture

```
                    ┌─────────────────────────────┐
  INGEST_CRON  ───▶ │ cron loop (main.py)         │
                    │ enqueues a "scheduled" run  │
                    └──────────────┬──────────────┘
                                   │ insert PENDING
 Admin UI / API ──▶ enqueue ──────┤
 (manual/refresh)                  ▼
                    ┌─────────────────────────────┐
                    │ deal_ingestion_runs (DB)    │
                    │ PENDING / RUNNING / ...     │
                    └──────────────┬──────────────┘
                                   │ poll every ~30s
                    ┌──────────────▼──────────────┐
                    │ poller worker (worker.py)   │
                    │ 1. mark stuck runs          │
                    │ 2. claim ONE pending run    │
                    │ 3. process it to completion │
                    └──────────────┬──────────────┘
                                   │
                                   ▼
                    Instagram scrape → LLM extract → geocode → DB → notify
```

The queue lives in Postgres, so a `PENDING` run survives restarts and is
processed by whichever app instance is running the poller.

## Components

| Component | Location | Responsibility |
| --- | --- | --- |
| Queue table | `deal_ingestion_runs` (`backend/telepromos/models/DealIngestionRun.py`) | Durable store of jobs + their outcomes |
| Enqueue API | `enqueue_ingestion_run` (`backend/telepromos/services/ingestion_runs.py`) | Insert a `PENDING` run, de-duplicating identical pending jobs |
| Cron enqueuer | `deals_ingestion_loop` (`backend/telepromos/main.py`) | Turns the `INGEST_CRON` schedule into `PENDING` jobs |
| Poller worker | `ingestion_poller_loop` (`backend/telepromos/worker.py`) | Unsticks stale runs, claims and processes one job per cycle |
| Processor | `process_ingestion_run` (`backend/telepromos/services/ingestion_runs.py`) | Runs the actual scrape/extract/geocode pipeline and records the outcome |
| Admin API | `backend/telepromos/routers/ingestion_admin.py` | List runs, queue a run, retry a run |
| Admin UI | `frontend/telepromos/src/pages/AdminIngestionPage.jsx` | Queue form, run history, retry button, live polling |

## Job lifecycle (state machine)

```
                     enqueue
                       │
                       ▼
                 ┌──────────┐   claim    ┌──────────┐
                 │ PENDING  │───────────▶│ RUNNING  │
                 └────▲─────┘            └────┬─────┘
                      │                       │
              retry   │      ┌────────────────┼────────────────┐
                      │      ▼                ▼                ▼
                 ┌────┴─────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐
                 │ (re)queue│ │SUCCESSFUL│ │ PARTIAL  │ │  FAILED  │
                 └────▲─────┘ └──────────┘ └──────────┘ └──────────┘
                      │                                       ▲
                      │            stuck after timeout        │
                      └──────────────┌──────────┐─────────────┘
                                     │  STUCK   │
                                     └──────────┘
```

Transitions enforced by the code:

- `PENDING → RUNNING` — claimed by the poller.
- `RUNNING → SUCCESSFUL` — every source succeeded.
- `RUNNING → PARTIAL` — at least one source succeeded and at least one failed.
- `RUNNING → FAILED` — a run-level error, or **all** sources failed.
- `RUNNING → STUCK` — still running after `INGESTION_STUCK_AFTER_SECONDS`.
- `PARTIAL | FAILED | STUCK → PENDING` — explicit retry (admin UI/API).
- `PENDING → RUNNING` — the retried/queued run is claimed again.

### Status meanings

| Status | Terminal? | Meaning |
| --- | --- | --- |
| `pending` | No | Queued, waiting for the poller |
| `running` | No | Claimed and currently processing |
| `successful` | Yes | All sources ingested without error |
| `partial` | Yes (retryable) | Some sources failed, others succeeded |
| `failed` | Yes (retryable) | Run-level failure or every source failed |
| `stuck` | Yes (retryable) | Was `running` for too long and got reaped |

`partial`, `failed`, and `stuck` all expose a **Retry** action in the admin UI,
which resets the row to `pending`.

## Processing cycle

Every `INGESTION_POLL_INTERVAL_SECONDS` (default **30s**) the worker runs one
cycle in `telepromos/worker.py`:

1. **Reap stuck runs.** `mark_stuck_runs` flips any `running` run whose
   `started_at` is older than `INGESTION_STUCK_AFTER_SECONDS` (default **300s**)
   to `stuck`, recording an explanatory error.
2. **Process at most one job.**
   - Acquire a Postgres **session advisory lock** (`pg_try_advisory_lock`). This
     guarantees only one worker across all instances processes jobs at a time.
     If the lock is held, the cycle is skipped.
   - Claim the oldest `pending` run with `SELECT … FOR UPDATE SKIP LOCKED`, set
     `status=running`, `started_at=now`, and `attempts += 1`.
   - Run `process_ingestion_run` to completion.
3. **Report health.** Log/inspect `running / max_concurrent` and `pending`
   counts.

Because the worker `await`s the run before starting the next cycle, concurrency
is naturally bounded at one job; the advisory lock makes that a *global*
guarantee (e.g. during Fly deploys with more than one machine).

### Why `FOR UPDATE SKIP LOCKED`?

It lets a worker atomically claim a pending row without a second worker picking
the same one, even if the advisory lock were ever bypassed (e.g. an older
instance during a rolling deploy). Combined with the advisory lock, both
duplicate-claim and concurrent-processing are prevented.

### Why an advisory lock *and* one-per-cycle?

Processing is sequential per process, but multiple app instances each run a
poller. The advisory lock turns "one per process" into "one globally".

## Health & observability

`GET /health` includes the latest poller snapshot (no DB query on the hot path):

```json
{
  "status": "ok",
  "ingestion": {
    "running": 0,
    "pending": 1,
    "max_concurrent": 1,
    "stuck_marked": 0,
    "checked_at": "2026-12-13T07:05:38+00:00"
  }
}
```

Each cycle logs a line such as:

```
Ingestion health: 0/1 running · 1 pending · 0 newly stuck
```

`running/max_concurrent` is displayed as `0/1` or `1/1`, which is also surfaced
on the admin page (`Scheduler: 1/1 running · 2 pending`).

## Data model

`deal_ingestion_runs` (see migration `0010_ingestion_job_queue.py`):

| Column | Type | Notes |
| --- | --- | --- |
| `id` | uuid | Primary key |
| `trigger` | varchar(32) | `scheduled`, `manual`, `refresh` |
| `status` | varchar(32) | See state machine |
| `created_at` | timestamptz | When the job was enqueued |
| `started_at` | timestamptz | When it was claimed (null while pending) |
| `finished_at` | timestamptz | Terminal timestamp |
| `posts_limit` | int | Per-run scrape depth |
| `source_id` | uuid → `deal_sources.id` | Null = all active sources |
| `notify` | bool | Whether to send Telegram notifications |
| `attempts` | int | Incremented on each claim (retries included) |
| `sources_total` / `sources_failed` | int | Per-source outcome counts |
| `new_deals` | int | Deals created by the run |
| `error` | text | Run-level error, if any |
| `results` | jsonb | Per-source results (`IngestionResult[]`) |

Indexes: `status`, `started_at`, and a composite `(status, created_at)` used by
the claim query.

## API surface

| Method & path | Purpose | Result |
| --- | --- | --- |
| `POST /api/admin/ingestion/run` | Queue a manual run | `202` + run row |
| `POST /api/admin/ingestion/runs/{id}/retry` | Re-queue `partial`/`failed`/`stuck` | `202` + run row, `409` if not retryable |
| `GET /api/admin/ingestion/runs` | List run history | `200` + run rows (newest first) |
| `POST /api/admin/deals/ingest` | Legacy admin trigger | `202` + run row |
| `POST /api/refresh` | External/manual refresh hook | `200` + `{queued, run_id, status}` |

All admin endpoints require a Telegram admin (existing `get_current_admin_user`
dependency).

## Admin UI behaviour

- The form now **queues** a job and shows “Run queued — the scheduler will
  process it within ~30s”.
- The run list shows all statuses and renders `0/1` scheduler health.
- `partial`, `failed`, and `stuck` rows have a **Retry** button that calls the
  retry endpoint and re-queues the job.
- While any run is `pending` or `running`, the page polls every ~15s so it
  reflects the worker picking the job up and finishing it.

## Configuration

| Env var | Default | Purpose |
| --- | --- | --- |
| `INGEST_CRON` | `30 8,13,18 * * *` | When the cron enqueuer creates scheduled runs |
| `INGEST_TIMEZONE` | `Asia/Singapore` | Timezone for the cron |
| `INGESTION_POLL_INTERVAL_SECONDS` | `30` | Poller cycle interval |
| `INGESTION_STUCK_AFTER_SECONDS` | `300` | Age at which a `running` run becomes `stuck` |
| `POSTS_PER_CREATOR` | `10` | Default scrape depth per source |

## Operational notes

- **Idempotency.** Re-processing a run is safe: `ingest_source_posts` skips
  Instagram shortcodes that already exist, so retries/duplicate runs do not
  create duplicate deals.
- **De-duplication.** `enqueue_ingestion_run` reuses an existing `pending` run
  with the same `trigger` + `source_id` instead of queuing a duplicate.
- **Machine availability.** The poller is an in-process task. With Fly's
  `min_machines_running = 1` a poller is always alive. If you ever scale to
  zero machines, `pending` jobs only advance once a machine wakes.
- **Long runs.** A legitimate run taking longer than
  `INGESTION_STUCK_AFTER_SECONDS` may be reaped as `stuck` by another instance;
  if the original worker later finishes it will overwrite the status with its
  real outcome. Raise the threshold if your runs are consistently slow.
- **Notification delivery.** `notify` is persisted per run, so a queued job
  still sends (or skips) Telegram notifications based on what was requested at
  enqueue time.

## Migrating an existing deployment

1. `alembic upgrade head` (runs `0010`), which:
   - adds `created_at`, `notify`, `attempts`,
   - makes `started_at` nullable,
   - migrates legacy `success → successful` (leaving `partial` as-is),
   - adds the `(status, created_at)` index.
2. Deploy the backend and frontend together. Until the frontend is redeployed it
   will render unknown statuses with the neutral badge fallback.
3. Any pre-existing `running` rows left by a crash will be reaped to `stuck` on
   the next poller cycle and can be retried from the admin page.
