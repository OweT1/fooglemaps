# Deal Bookmarks

This document describes the plan for user bookmarks in the TelePromos Telegram
Mini App. A signed-in Telegram user can save any deal, see their saved deals in
a dedicated tab, and spot/filter them on the map.

Bookmarks are the first per-user relationship between `telegram_users` and
`deals`; there is no existing favourite/saved implementation to extend.

## Goals

- Let a user bookmark or un-bookmark a deal from the list, the detail page, and
  the map preview.
- Persist bookmarks per Telegram user in Postgres.
- Add a **Bookmarks** tab (5th tab) that lists the user's saved deals.
- Show a bookmark indicator on saved map pins and offer a **Bookmarked** map
  filter that combines with the existing status filter.
- Keep the experience optimistic and usable on slow connections.
- Keep working in local dev mode (`?dev=1`), where Telegram `initData` is absent.

## User experience

- **Deal card:** a small bookmark icon sits in the right column above the
  status pill. Tapping it toggles the bookmark without navigating into the deal.
- **Deal detail:** the same toggle appears in the header row.
- **Map preview sheet:** a bookmark action appears in the action row.
- **Bookmarks tab:** a new bottom-nav tab between Map and Me. The page mirrors
  the Deals page (category sections, Active/Upcoming/Expired filters) but is
  sourced from the user's saved deals. Empty state explains how to save a deal.
- **Map:** saved deals always show a small bookmark badge on their pin. A
  separate "Bookmarked" toggle in the map panel restricts the visible pins to
  saved deals while preserving the current status/category filters.

## Architecture

```
                    ┌──────────────────────────────┐
 Telegram user  ──▶ │ BookmarksContext (frontend)  │
 (initData)         │  ids: Set, bookmarks: Deal[] │
                    └───────┬──────────────┬───────┘
                            │ PUT/DELETE   │ GET /api/me/bookmarks
                            ▼              ▼
                    ┌──────────────────────────────┐
                    │ bookmarks router (FastAPI)   │
                    │ get_current_telegram_user    │
                    └──────────────┬───────────────┘
                                   │
                                   ▼
                    ┌──────────────────────────────┐
                    │ deal_bookmarks (Postgres)    │
                    │ (telegram_user_id, deal_id)  │
                    └──────────────────────────────┘
```

Deals already have stable UUID primary keys, so a bookmark survives re-ingestion
of its source post. Deleting a deal cascades its bookmarks.

## Data model

New join table `deal_bookmarks` (migration `0011_deal_bookmarks.py`,
`down_revision = "0010"`):

| Column             | Type                       | Notes                  |
| ------------------ | -------------------------- | ---------------------- |
| `telegram_user_id` | uuid → `telegram_users.id` | `ON DELETE CASCADE`    |
| `deal_id`          | uuid → `deals.id`          | `ON DELETE CASCADE`    |
| `created_at`       | timestamptz                | `server_default now()` |

- Composite primary key `(telegram_user_id, deal_id)` makes bookmarks idempotent
  and prevents duplicates.
- Index `ix_deal_bookmarks_deal_id` supports cascade deletes by `deal_id`.
- No surrogate id and no extra columns (a bookmark is just the relationship).

Model: `backend/telepromos/models/DealBookmark.py`, registered in
`backend/telepromos/models/__init__.py`.

## API surface

New router `backend/telepromos/routers/bookmarks.py` with
`APIRouter(prefix="/api/me/bookmarks", tags=["bookmarks"])` and the existing
`get_current_telegram_user` dependency. Registered in
`telepromos/routers/__init__.py` and included in `telepromos/main.py` (prefix is
baked in, like `me_router`).

| Method & path                        | Purpose                             | Result                                                                  |
| ------------------------------------ | ----------------------------------- | ----------------------------------------------------------------------- |
| `GET /api/me/bookmarks`              | List the current user's saved deals | `200` + `GeoJSONFeatureCollection`, newest bookmark first               |
| `PUT /api/me/bookmarks/{deal_id}`    | Save a deal (idempotent)            | `200` + `{deal_id, bookmarked: true}`; `404` if the deal does not exist |
| `DELETE /api/me/bookmarks/{deal_id}` | Remove a bookmark (idempotent)      | `204`                                                                   |

`GET` returns the same GeoJSON property shape as `GET /api/deals`, plus a
`bookmarked_at` timestamp, so the frontend can reuse its existing `parseDeals`
flattening and `DealCard` rendering.

### Reusing deal serialization

`routers/deals.py` currently builds GeoJSON features inline. Extract the
coordinate columns and feature builder into
`telepromos/services/deals_geo.py`:

- geometry cast (`ST_Y`/`ST_X` columns),
- `deal_feature_from_row(row)`,
- optional `deal_feature_select()` helper.

`routers/deals.py` and `routers/bookmarks.py` both use it. This is a refactor
with no behaviour change to `/api/deals`.

## Frontend state

New `frontend/telepromos/src/context/BookmarksContext.jsx`, provided **inside**
`DealsProvider` in `App.jsx`:

- `bookmarks`: parsed deal objects for the current user.
- `ids`: `Set` of bookmarked deal IDs for O(1) checks.
- `loading`, `error`.
- `refresh()`: `GET /me/bookmarks` and parse the GeoJSON.
- `isBookmarked(id)`.
- `toggleBookmark(deal)`: optimistic add/remove, then `PUT`/`DELETE`; roll back
  on failure.

`parseDeals` moves from `DealsContext.jsx` into `utils/deal.js` so both contexts
share it.

### Dev mode

Telegram `initData` is unavailable under `?dev=1`, so the API cannot identify the
user. `BookmarksContext` falls back to:

- persisting IDs in `localStorage` under `telepromos:bookmarks`,
- deriving the `bookmarks` array from `useDeals()`,
- skipping the network calls.

The component API stays identical, so UI code does not branch on dev mode.

## UI changes

### Reusable control

New `components/BookmarkButton.jsx`:

- inline bookmark SVG (filled when saved, outline when not),
- accessible label (`Save deal` / `Remove bookmark`),
- optional `stopPropagation` so it can live inside the clickable `DealCard`
  `<Link>` without navigating.

### Places it appears

- `components/DealCard.jsx`: right column above the status pill. The card root is
  a `Link`, so the handler calls `preventDefault()` and `stopPropagation()`.
- `pages/DealDetailPage.jsx`: header action row next to the title.
- `pages/MapPage.jsx` `PreviewSheet`: action row next to View details/Directions.

### Bookmarks page

New `pages/BookmarksPage.jsx`:

- header "Bookmarks" plus saved count,
- same Active/Upcoming/Expired segmented filters as `DealsPage`,
- category sections and `DealCard` list from `bookmarks`,
- loading/error states and an empty state ("Open a deal and tap the bookmark
  icon to save it here.").

### Navigation

- `App.jsx`: add `<Route path="/bookmarks" element={<BookmarksPage />} />` and
  wrap routes in `BookmarksProvider`.
- `components/BottomNav.jsx`: add a `BookmarkIcon` and a 5th tab
  `{ to: "/bookmarks", label: "Bookmarks", Icon: BookmarkIcon }` between Map and
  Me. About stays where it is.

## Map behaviour

- `markerIcon(deal, selected, bookmarked)` adds a badge to the generated pin HTML
  (`<span class="deal-pin-bookmark">`) when saved.
- CSS in `index.css` adds `.deal-pin-bookmark` (top-right of the pin, counter-
  rotated to match `.deal-pin-dot`), using the primary colour so it reads on
  every category colour.
- `visibleDeals` and `noLocationDeals` predicates honour
  `bookmarkedOnly` in addition to the existing status/category filters.
- An independent **Bookmarked** toggle lives in the map panel (near Fit/Near me),
  not in the All/Active/Upcoming segmented control, so it can be combined with
  a status.
- Markers recompute when the bookmark `Set` changes so toggles reflect instantly.

The map already hides expired deals; bookmarked expired deals therefore stay off
the map but remain visible in the Bookmarks tab's Expired filter.

## Edge cases

- Re-bookmarking an existing bookmark is a no-op (`ON CONFLICT DO NOTHING`).
- Deleting a deal cascades bookmarks (FK).
- Un-bookmarking a deal that is not saved is a no-op (`204`).
- Bookmarks work for upcoming and expired deals; the Bookmarks page filter
  controls what is shown.
- If a bookmarked deal is outside the Deals context's `limit=200` window, the
  Bookmarks page still renders it because `GET /api/me/bookmarks` returns the
  full bookmarked rows, not just IDs.

## Testing & verification

Backend:

- `python -m compileall telepromos`
- import check for models, schemas, routers, and `main`
- `alembic heads` shows `0011`; `alembic upgrade head` where a Postgres instance
  is available
- manual `GET/PUT/DELETE` against a dev server with a valid `initData` (or a
  direct DB seed for local testing)

Frontend:

- `npm run lint` and `npm run build` in `frontend/telepromos`
- manual: toggle from card/detail/map, reload persistence, map badge + filter,
  bookmarks tab filters and empty state

## Rollout

1. Apply migration `0011` (`alembic upgrade head`).
2. Deploy backend and frontend together; the new endpoints are additive.
3. No backfill is required — users start with an empty bookmark list.

## Implementation order (atomic commits)

1. `feat: add deal bookmarks table and migration`
2. `feat: add bookmark API endpoints`
3. `feat: add bookmarks context and bookmark buttons`
4. `feat: add bookmarks page and navigation tab`
5. `feat: indicate and filter bookmarks on the map`

Each step is independently verifiable; steps 3-5 depend on step 2.
