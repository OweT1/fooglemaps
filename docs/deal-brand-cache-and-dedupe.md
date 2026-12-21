# Deal Brands, Location Cache, and Deduplication

> **Status: Implemented** — migrations `0014_brand_cache_and_dedupe.py` and
> `0015_deal_post_location_metadata.py`

This document describes the remodel of TelePromos deal ingestion from
one-off venue extraction to brand-owned outlets, reusable location caching, and
same-brand deal deduplication.

## Goals

- Treat a merchant/brand as a stable entity that can own many outlets.
- Cache brand outlets centrally and reuse them for future deals for up to three
  months instead of re-searching Google Places for every post.
- Let deal text decide which brand outlets are actually covered by a promotion.
- Skip reposts/reminders of an existing active deal for the same brand.
- Keep the public deal/map API unchanged by preserving `deal_locations` as the
  per-deal effective snapshot.
- Give admins a picker backed by the brand cache, with one-off custom locations
  as a separate case.

## High-level flow

```
Instagram post
      │
      ▼
LLM extraction
(title, brand_name, venue_name, locations, excluded_locations,
 applies_to_all_outlets, outlet_search_query, offer fields)
      │
      ▼
Resolve brand
(normalized match → pg_trgm → LLM tie-break → new brand)
      │
      ▼
Dedupe against non-expired deals for that brand
(no candidates → skip LLM; candidates → LLM)
      │
      ├── duplicate → mark DealPost skipped_duplicate
      │
      ▼
Refresh/use brand outlet cache (90-day TTL)
      │
      ▼
Select effective outlets for this deal
(include/exclude hints from the caption)
      │
      ▼
Materialize deal_locations
      │
      ▼
Public API / map / notifications
```

Dedupe runs **before** brand location refresh. A duplicate repost should not
spend a Google Places lookup or mutate the brand cache.

## Data model

### `deal_brands`

Canonical brand identity. Key columns:

| Column | Purpose |
| --- | --- |
| `canonical_name` | Human-readable brand name used in logs/admin UI |
| `normalized_name` | Stable normalized key; unique across brands |
| `aliases` | Reserved for future alias storage |
| `default_outlet_search_query` | Reused Google Places query for the brand |
| `locations_fetched_at` | Start of the 90-day outlet cache TTL |
| `locations_source` | Last cache source: `google_places`, `explicit`, `post`, `none`, `backfill` |

A GIN trigram index on `normalized_name` supports fuzzy candidate lookup via
PostgreSQL `pg_trgm`.

### `deal_brand_locations`

The canonical cached outlet list for a brand. Admin users never edit this table
directly; ingestion populates it.

| Column | Purpose |
| --- | --- |
| `brand_id` | Owning brand, cascade delete |
| `venue_name` / `address` | Outlet display fields |
| `place_id` | Google Place ID, when available |
| `geom` | PostGIS point |
| `is_active` | Allows a full Google Places refresh to retire missing outlets |
| `source` | `google_places`, `explicit`, `post`, `backfill` |
| `last_seen_at` | Last time the outlet was observed |

Indexes enforce uniqueness by `(brand_id, place_id)` when a Place ID exists and
support lookup by brand plus normalized address/name.

### Deal-side columns

| Table | Column | Purpose |
| --- | --- | --- |
| `deals` | `brand_id` | Links a deal to its resolved brand |
| `deal_locations` | `brand_location_id` | Links an effective deal location back to the cached outlet |
| `deal_posts` | `ingest_status` | `pending`, `ingested`, `no_deal`, `no_location`, `skipped_duplicate` |
| `deal_posts` | `duplicate_of_deal_id` | Existing active deal matched by dedupe |
| `deal_posts` | `dedupe_reason` | Short LLM/exclusion reason |
| `deal_posts` | `dedupe_confidence` | `high` / `medium` / `low` when returned by the LLM |
| `deal_posts` | `caption` | Stored Instagram caption used by extraction/dedupe without refetching |
| `deal_posts` | `raw_json` | Original scraped payload, kept for audit and backfill |
| `deal_posts` | `location_name` | Instagram location name captured at scrape time |
| `deal_posts` | `lat` / `lng` | Instagram post coordinates captured at scrape time |

`deal_locations` remains the effective snapshot consumed by the Mini App. The
public deal schemas and map query were not changed.

## Extraction

`backend/telepromos/services/deals_extractor.py` asks the LLM for:

- `brand_name`: stable merchant identity; falls back to `venue_name`.
- `venue_name`: venue or brand where the deal is available.
- `locations`: outlets where the promo is valid.
- `excluded_locations`: outlets explicitly excluded by the promo.
- `applies_to_all_outlets`: true for all-outlets/islandwide promos, including
  "all outlets except ...".
- `outlet_search_query`: a Google Maps query for brand-wide outlet discovery.

Output is clamped to the existing enum/range constraints. The ingestion code
falls back to Instagram location names when extraction does not provide a
venue.

## Brand resolution

`backend/telepromos/services/brands.py` resolves the extracted brand name in
four layers:

1. **Exact normalized match** — wins immediately.
2. **High trigram similarity** — top score at least `0.92` and at least `0.03`
   ahead of the second candidate.
3. **Ambiguous similarity** — top score at least `0.75` is checked by an LLM
   using the extracted name, candidate name/normalized name, and caption.
4. **New brand** — created when no candidate is strong enough, the LLM rejects
   the match, or the LLM is unavailable/uncertain.

Normalization lowercases, collapses whitespace, replaces `&` with `and`,
removes punctuation except `+`/`-`, and drops trailing `sg` / `singapore`.

The LLM is deliberately conservative: uncertainty does not merge brands.

## Deal deduplication

`backend/telepromos/services/deals_deduper.py` compares a new extracted deal
against existing **non-expired** deals for the same brand.

- Only the newest 30 candidate deals are loaded.
- With zero candidates, dedupe returns `no_active_candidates` without calling an
  LLM.
- With candidates, the LLM receives the new deal fields, source caption, and the
  same fields for each candidate.
- A duplicate is accepted only when:
  - `duplicate=true`,
  - `matched_deal_id` is one of the supplied candidate IDs, and
  - confidence is `high` or `medium`.
- Low confidence, missing/invalid match IDs, LLM errors, and uncertain answers
  all fall back to **not** skipping the deal.

The matched post is persisted with `ingest_status='skipped_duplicate'`, the
matched deal ID, reason, and confidence. This makes duplicate decisions
auditable instead of silently discarding posts.

On re-extract/re-ingest, the current deal's own ID is excluded from candidates
so a post can be refreshed without matching itself.

## Brand outlet cache

`backend/telepromos/services/brand_locations.py` owns cache behaviour.

### TTL

`BRAND_LOCATION_TTL_DAYS = 90`, measured from `deal_brands.locations_fetched_at`.

A fresh cache is reused. If the deal has explicit locations not already in the
cache, those are geocoded and added without deactivating existing outlets.

A cache seeded only from `explicit`, `post`, or `none` is considered partial. A
deal that needs brand-wide coverage (`applies_to_all_outlets`, a generic
Singapore address, or no explicit locations) can trigger a full refresh even if
the partial cache is fresh.

### Discovery order

When a refresh is required, discovery proceeds in this order:

1. **Google Places** using `outlet_search_query`, the brand's stored default
   query, canonical name, or extracted venue name. Singapore-only results are
   accepted. A successful Places search deactivates outlets that disappeared.
2. **Explicit locations** from the deal, geocoded and filtered to Singapore.
3. **Post location fallback** using post coordinates/extracted address or a
   single `resolve_place()` lookup.
4. **No outlets** — allowed only for clear all-outlets/generic-address deals.

If discovery fails but stale cached rows exist, ingestion logs a warning and
uses the stale cache. Generic Singapore addresses are not accepted with
suspicious centroid coordinates.

### Selecting effective outlets for a deal

The full cache is the source of truth, but each deal only materializes the
outlets its terms cover:

- Start with all active brand outlets.
- If the deal is not all-outlets and has explicit valid `locations`, keep only
  cached outlets matching those hints. If nothing matches, fall back to all
  cached outlets and log a warning.
- Remove cached outlets matching `excluded_locations`.

This supports "all outlets except X" without storing negative rows per deal.

### Materialization

Selected outlets are copied into `deal_locations` with their
`brand_location_id`, name, address, place ID, and geometry. Existing deals are
not rewritten when the brand cache refreshes. A re-extract or admin save is what
changes a deal's effective location snapshot.

## One-off scraping and re-extraction

Instagram scraping happens when a source ingestion runs and when an admin
explicitly requests a re-scrape. Re-extracting from stored data never calls
Instagram. The stored caption, raw payload, location name, and coordinates from
the last scrape are used instead.

The services are split in
`backend/telepromos/services/deals_ingestor.py`:

| Function | Network access | Effect |
| --- | --- | --- |
| `ingest_source_posts()` | Fetches creator posts | Creates `DealPost` rows, stores scraped data, then extracts deals for new posts |
| `rescrape_deal_post()` | Fetches one Instagram post | Updates stored caption/metadata and marks the post `pending`; does not change deals |
| `reextract_deal_post()` | None | Re-runs extraction, dedupe, brand resolution, and location materialization from stored data; replaces deals for that post |
| `reingest_deal_post()` | Fetches one Instagram post | Compatibility wrapper: rescrape followed by re-extract |

Re-extraction preserves the canonical `Deal` ID and bookmarks when one deal
exists, deletes extra deal rows, and clears prior dedupe state before checking
duplicates again. If LLM extraction fails to find a venue, existing deals are
left untouched and the post is marked `no_deal`.

Migration `0015_deal_post_location_metadata.py` adds the stored location fields
and backfills them from `raw_json` so older posts can be re-extracted without a
new Instagram fetch.

### Batch re-extraction

`backend/scripts/reextract_active_deals.py` re-extracts all active deals from
their stored posts without contacting Instagram. Active means `valid_until` is
null or in the future, matching the Mini App and dedupe filters. Deals that
share a source post are processed once, and active deals without a source post
are reported and skipped.

Run from `backend/`:

```bash
uv run python scripts/reextract_active_deals.py --dry-run
uv run python scripts/reextract_active_deals.py
```

Each post is committed separately; failures are logged and counted so remaining
posts continue.

## Admin workflow

### API

| Method & path | Purpose |
| --- | --- |
| `GET /api/admin/deals/{id}/brand-locations` | List active cached outlets for the deal's brand, with `included` and `deal_location_id` flags |
| `PATCH /api/admin/deals/{id}` | Save deal fields and effective locations |
| `POST /api/admin/deals/{id}/rescrape` | Fetch the source post from Instagram and update stored caption/metadata only |
| `POST /api/admin/deals/{id}/reextract` | Rebuild deals from stored caption/metadata without contacting Instagram |
| `POST /api/admin/deals/{id}/reingest` | Compatibility action that rescrapes and then re-extracts |

The PATCH accepts:

```json
{
  "selected_brand_location_ids": ["<deal_brand_location_id>"],
  "locations": [
    { "venue_name": "One-off outlet", "address": "...", "lat": 1.3, "lng": 103.8 }
  ]
}
```

- `selected_brand_location_ids` replaces all brand-linked `deal_locations`
  with fresh copies from the cache.
- `locations` after a brand selection are treated as custom one-off outlets.
- If no brand cache exists for the deal, the UI sends the legacy `locations`
  payload, preserving any `brand_location_id` values still known.

The brand cache itself is never mutated by admin edits.

### UI

`frontend/telepromos/src/pages/AdminDealEditPage.jsx` has two location tabs:

- **Brand locations** — checkbox picker sourced from
  `GET /api/admin/deals/{id}/brand-locations`.
- **Custom locations** — one-off venue/address/lat/lng rows not tied to the
  cache.

The "Selected for this deal" list shows both kinds so admins can see the
effective snapshot that will be saved.

`AdminDealsPage.jsx` exposes two explicit post actions for deals with a source
post:

- **Re-scrape from IG** — updates only the stored Instagram data.
- **Re-extract from stored info** — rebuilds deal fields and effective locations
  without an Instagram request.

The legacy combined re-ingest remains available as an API but is no longer the
primary admin action.

## Migration and backfill

Migration `0014_brand_cache_and_dedupe.py`:

- enables `pg_trgm`;
- creates `deal_brands` and `deal_brand_locations`;
- adds brand/dedupe columns and indexes;
- groups existing deals by a conservative whitespace/case normalization of
  `deals.venue_name`;
- seeds `deal_brand_locations` from existing `deal_locations`;
- links existing `deal_locations` to cached rows by Place ID, or by matching
  name and address when Place IDs are unavailable;
- sets `locations_fetched_at`/`locations_source='backfill'` only for brands that
  already had location rows.

The backfill intentionally avoids fuzzy group creation. Future ingests use full
brand resolution and may merge/refine brands over time.

Migration `0015_deal_post_location_metadata.py` adds nullable
`location_name`, `lat`, and `lng` columns to `deal_posts` and backfills them from
the stored `raw_json` payload. This lets re-extraction reuse Instagram location
metadata captured during the original scrape.

## Operational notes

- Existing deals keep their original effective locations after a cache refresh.
- Deals without a resolved brand skip dedupe and have no brand-location picker.
- A brand may be created before a duplicate decision; this is harmless and
  prevents repeated resolution work for the same name.
- LLM failures do not stop ingestion. Dedupe failures continue without skip;
  brand-resolution uncertainty creates a new brand.
- A successful Google Places refresh uses `deactivate_missing=true`; explicit
  and post seeds are additive.
- Admin custom locations do not create brand cache rows.
- No new environment variables are required. Thresholds and TTL are constants
  in the service modules.

## Relevant files

| Area | Files |
| --- | --- |
| Migration | `backend/alembic/versions/0014_brand_cache_and_dedupe.py`, `0015_deal_post_location_metadata.py` |
| Models | `backend/telepromos/models/DealBrand.py`, `DealBrandLocation.py`, `Deal.py`, `DealLocation.py`, `DealPost.py` |
| Extraction | `backend/telepromos/services/deals_extractor.py` |
| Brand resolution | `backend/telepromos/services/brands.py` |
| Location cache | `backend/telepromos/services/brand_locations.py` |
| Dedupe | `backend/telepromos/services/deals_deduper.py` |
| Ingestion pipeline | `backend/telepromos/services/deals_ingestor.py` |
| Admin API | `backend/telepromos/routers/deals_admin.py` |
| Schemas | `backend/telepromos/schemas/admin.py`, `backend/telepromos/schemas/deal.py` |
| Admin UI | `frontend/telepromos/src/pages/AdminDealEditPage.jsx`, `AdminDealsPage.jsx` |
| Scripts | `backend/scripts/reextract_active_deals.py`, `backend/scripts/reingest_suspicious_centroid.py` |

## Verification

Backend:

```bash
cd backend
python3 -m py_compile \
  alembic/versions/0014_brand_cache_and_dedupe.py \
  alembic/versions/0015_deal_post_location_metadata.py \
  telepromos/services/brands.py \
  telepromos/services/brand_locations.py \
  telepromos/services/deals_deduper.py \
  telepromos/services/deals_ingestor.py
uv run alembic upgrade head
```

Frontend:

```bash
cd frontend/telepromos
npm run build
```

Manual checks:

1. Ingest two reposts with the same brand/promo; the second post should become
   `skipped_duplicate` and no new deal should be created.
2. Ingest two genuinely different promos for the same brand; both deals should
   remain.
3. Confirm a fresh cache is reused on later posts and that an all-outlets deal
   materializes multiple `deal_locations`.
4. In admin, toggle brand locations and add a custom location; after save,
   reopen the deal and confirm the effective rows are unchanged from what was
   selected.
5. Use **Re-extract from stored info** and confirm no Instagram request is made.
6. Use **Re-scrape from IG**, confirm the stored caption/metadata changes, then
   re-extract to apply it.
