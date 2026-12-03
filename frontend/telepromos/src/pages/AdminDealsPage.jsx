import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { apiFetch, isDevMode } from "../api";
import { FIXTURES } from "../data/deals";
import CenteredMessage from "../components/CenteredMessage";
import { dealStatus } from "../utils/deal";

const STATUS_FILTERS = [
  { key: "all", label: "All" },
  { key: "active", label: "Active" },
  { key: "upcoming", label: "Upcoming" },
  { key: "expired", label: "Expired" },
];

function fixtureAdminDeals() {
  return FIXTURES.features.map((feature) => {
    const props = feature.properties;
    return {
      id: props.id,
      title: props.title,
      description: props.description ?? "",
      venue_name: props.venue_name,
      category: props.category ?? "others",
      address: props.address ?? "",
      lat: feature.geometry?.coordinates?.[1] ?? null,
      lng: feature.geometry?.coordinates?.[0] ?? null,
      discount_text: props.discount_text ?? "",
      pct_off: props.pct_off ?? null,
      valid_from: props.valid_from ?? null,
      valid_until: props.valid_until ?? null,
      terms: props.terms ?? "",
      source_post_id: props.source_post_id ?? null,
      source_post_url: props.source_post_url ?? null,
      created_at: props.created_at ?? null,
      updated_at: props.updated_at ?? props.created_at ?? null,
    };
  });
}

function formatDateTime(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString("en-SG", { dateStyle: "medium", timeStyle: "short" });
}

function formatCoordinates(lat, lng) {
  if (lat == null || lng == null) return "—";
  return `${Number(lat).toFixed(6)}, ${Number(lng).toFixed(6)}`;
}

function Detail({ label, value }) {
  return (
    <div className="min-w-0">
      <dt className="text-content-muted">{label}</dt>
      <dd className="mt-0.5 break-words text-content-secondary">{value || "—"}</dd>
    </div>
  );
}

function formatMediaSource(value) {
  if (value === "telegram") return "Telegram";
  if (value === "instagram") return "Instagram";
  return value || "Unknown";
}

export default function AdminDealsPage() {
  const [deals, setDeals] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("all");
  const [reloadKey, setReloadKey] = useState(0);

  const [sources, setSources] = useState([]);
  const [sourcesLoading, setSourcesLoading] = useState(false);
  const [showIngest, setShowIngest] = useState(false);
  const [ingestSourceId, setIngestSourceId] = useState("");
  const [postsLimit, setPostsLimit] = useState("10");
  const [notify, setNotify] = useState(true);
  const [ingesting, setIngesting] = useState(false);
  const [ingestError, setIngestError] = useState(null);
  const [ingestResult, setIngestResult] = useState(null);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const data = isDevMode
          ? fixtureAdminDeals()
          : await apiFetch("/admin/deals?limit=200");
        if (!cancelled) setDeals(data);
      } catch (e) {
        if (!cancelled) setError(e.message);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    load();
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  async function loadSources() {
    setSourcesLoading(true);
    setIngestError(null);
    try {
      const data = isDevMode
        ? [
            { id: "fixture-1", username: "sgfooddeals", media_source: "instagram", is_active: true },
            { id: "fixture-2", username: "promoalerts", media_source: "telegram", is_active: true },
          ]
        : await apiFetch("/admin/deals/sources?limit=200");
      setSources(data);
    } catch (e) {
      setIngestError(e.message);
    } finally {
      setSourcesLoading(false);
    }
  }

  async function openIngest() {
    setShowIngest(true);
    setIngestResult(null);
    setIngestError(null);
    if (sources.length === 0) await loadSources();
  }

  async function submitIngest(event) {
    event.preventDefault();
    if (isDevMode) return;
    setIngesting(true);
    setIngestError(null);
    setIngestResult(null);
    try {
      const payload = {
        posts_limit: Math.max(1, Math.min(50, Number(postsLimit) || 10)),
        notify,
      };
      if (ingestSourceId) payload.source_id = ingestSourceId;
      const data = await apiFetch("/admin/deals/ingest", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setIngestResult(data);
      setReloadKey((key) => key + 1);
      await loadSources();
    } catch (e) {
      setIngestError(e.message);
    } finally {
      setIngesting(false);
    }
  }

  const filteredDeals = useMemo(() => {
    const q = query.trim().toLowerCase();
    return deals.filter((deal) => {
      if (status !== "all" && dealStatus(deal) !== status) return false;
      if (!q) return true;
      return [deal.title, deal.venue_name, deal.category, deal.address, deal.discount_text]
        .filter(Boolean)
        .some((value) => String(value).toLowerCase().includes(q));
    });
  }, [deals, query, status]);

  if (loading) return <CenteredMessage text="Loading admin deals..." />;

  if (error) {
    return (
      <CenteredMessage text={error}>
        <button
          className="text-xs text-primary font-medium"
          onClick={() => setReloadKey((key) => key + 1)}
        >
          Retry
        </button>
      </CenteredMessage>
    );
  }

  return (
    <div className="px-4 pt-4 pb-8">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h1 className="text-lg font-bold text-content">Deals admin</h1>
          <p className="mt-0.5 text-xs text-content-muted">
            Review and edit deal configuration
          </p>
        </div>
        <div className="flex gap-2 rounded-lg border border-border bg-card p-2">
          <button
            type="button"
            className="rounded-md border border-border bg-surface px-3 py-1.5 text-xs font-medium text-content-secondary"
            onClick={openIngest}
          >
            Ingest data
          </button>
          <button
            type="button"
            className="rounded-md border border-border bg-surface px-3 py-1.5 text-xs font-medium text-content-secondary"
            onClick={() => setReloadKey((key) => key + 1)}
          >
            Refresh
          </button>
        </div>
      </div>

      {showIngest ? (
        <section className="mt-4 rounded-lg border border-border bg-card p-4">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 className="text-sm font-semibold text-content">Ingest deals</h2>
              <p className="mt-0.5 text-xs text-content-muted">
                Pull posts from a configured source and run deal extraction.
              </p>
            </div>
            <button
              type="button"
              className="text-xs font-medium text-content-muted"
              onClick={() => setShowIngest(false)}
            >
              Close
            </button>
          </div>

          <form className="mt-3 space-y-3" onSubmit={submitIngest}>
            <label className="block">
              <span className="text-xs font-semibold text-content-secondary">Source</span>
              <select
                value={ingestSourceId}
                onChange={(event) => setIngestSourceId(event.target.value)}
                className="mt-1 w-full rounded-md border border-border bg-surface px-3 py-2 text-sm text-content"
                disabled={sourcesLoading || ingesting}
              >
                <option value="">All active Instagram sources</option>
                {sources.map((source) => (
                  <option key={source.id} value={source.id}>
                    {source.username} ({formatMediaSource(source.media_source)}
                    {source.is_active ? "" : ", inactive"})
                  </option>
                ))}
              </select>
            </label>

            <label className="block">
              <span className="text-xs font-semibold text-content-secondary">Posts to ingest</span>
              <input
                type="number"
                min="1"
                max="50"
                value={postsLimit}
                onChange={(event) => setPostsLimit(event.target.value)}
                className="mt-1 w-full rounded-md border border-border bg-surface px-3 py-2 text-sm text-content"
                disabled={ingesting}
              />
              <span className="mt-1 block text-[11px] text-content-muted">
                Max 50 posts per source. Existing post shortcodes are skipped.
              </span>
            </label>

            <label className="flex items-center gap-2 text-xs text-content-secondary">
              <input
                type="checkbox"
                checked={notify}
                onChange={(event) => setNotify(event.target.checked)}
                disabled={ingesting}
              />
              Send Telegram notifications for new deals
            </label>

            {isDevMode ? (
              <p className="text-[11px] text-content-muted">
                Dev mode: ingestion is disabled; this form shows the intended flow.
              </p>
            ) : null}

            {ingestError ? (
              <p className="text-xs text-danger">{ingestError}</p>
            ) : null}

            {ingestResult ? (
              <div className="rounded-md bg-surface px-3 py-2 text-xs text-content-secondary">
                <div className="font-medium text-content">
                  Ingested {ingestResult.total_new_deals} new deal
                  {ingestResult.total_new_deals === 1 ? "" : "s"}
                  {ingestResult.notified ? " and notified users" : ""}.
                </div>
                {ingestResult.sources?.length ? (
                  <ul className="mt-1 space-y-0.5">
                    {ingestResult.sources.map((result) => (
                      <li key={result.source_id}>
                        {result.username}: {result.new_deals} new
                        {result.error ? ` (${result.error})` : ""}
                      </li>
                    ))}
                  </ul>
                ) : null}
              </div>
            ) : null}

            <div className="flex gap-2">
              <button
                type="submit"
                className="rounded-md bg-primary px-3 py-2 text-xs font-semibold text-primary-on disabled:opacity-60"
                disabled={ingesting || isDevMode}
              >
                {ingesting ? "Ingesting..." : "Run ingestion"}
              </button>
              <button
                type="button"
                className="rounded-md border border-border px-3 py-2 text-xs font-medium text-content-secondary"
                onClick={loadSources}
                disabled={sourcesLoading || ingesting}
              >
                {sourcesLoading ? "Loading sources..." : "Reload sources"}
              </button>
            </div>
          </form>
        </section>
      ) : null}

      <section className="mt-4 rounded-lg border border-border bg-card p-3">
        <input
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Search title, venue, address or discount"
          className="w-full rounded-md border border-border bg-surface px-3 py-2 text-sm text-content placeholder:text-content-muted"
        />
        <div className="mt-3 flex gap-2 overflow-x-auto">
          {STATUS_FILTERS.map((filter) => (
            <button
              key={filter.key}
              type="button"
              className={`shrink-0 rounded-full px-3 py-1.5 text-xs font-semibold ${
                status === filter.key
                  ? "bg-primary text-primary-on"
                  : "bg-surface text-content-muted"
              }`}
              onClick={() => setStatus(filter.key)}
            >
              {filter.label}
            </button>
          ))}
        </div>
      </section>

      <p className="mt-4 text-xs text-content-muted">
        {filteredDeals.length} of {deals.length} deals
      </p>

      {filteredDeals.length === 0 ? (
        <CenteredMessage text="No deals match this filter" />
      ) : (
        <div className="mt-3 flex flex-col gap-3">
          {filteredDeals.map((deal) => (
            <Link
              key={deal.id}
              to={`/admin/deals/${deal.id}/edit`}
              className="block rounded-lg border border-border bg-card p-4"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="rounded-full bg-surface px-2 py-0.5 text-[10px] font-semibold uppercase text-content-muted">
                      {dealStatus(deal)}
                    </span>
                    {deal.pct_off != null ? (
                      <span className="text-[11px] font-semibold text-primary">
                        {deal.pct_off}% off
                      </span>
                    ) : null}
                  </div>
                  <h2 className="mt-1.5 break-words text-sm font-semibold text-content">
                    {deal.title}
                  </h2>
                  <p className="mt-0.5 text-xs text-content-secondary">{deal.venue_name}</p>
                </div>
                <span className="shrink-0 text-xs font-medium text-primary">Edit</span>
              </div>

              <dl className="mt-3 grid grid-cols-2 gap-x-3 gap-y-2 text-xs">
                <Detail label="Category" value={deal.category} />
                <Detail label="Address" value={deal.address} />
                <Detail label="Discount" value={deal.discount_text} />
                <Detail label="Valid from" value={formatDateTime(deal.valid_from)} />
                <Detail label="Valid until" value={formatDateTime(deal.valid_until)} />
                <Detail
                  label="Coordinates"
                  value={formatCoordinates(deal.lat, deal.lng)}
                />
                <Detail
                  label="Source"
                  value={deal.source_post_url ? "Instagram" : deal.source_post_id}
                />
                <Detail label="Created" value={formatDateTime(deal.created_at)} />
                <Detail label="Updated" value={formatDateTime(deal.updated_at)} />
              </dl>

              {deal.description ? (
                <p className="mt-3 line-clamp-2 text-xs leading-relaxed text-content-secondary">
                  {deal.description}
                </p>
              ) : null}
              {deal.terms ? (
                <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-content-muted">
                  Terms: {deal.terms}
                </p>
              ) : null}
            </Link>
          ))}
        </div>
      )}

      {isDevMode ? (
        <p className="mt-4 text-[11px] text-center text-content-muted">
          Dev mode: fixture data only, edits are not saved
        </p>
      ) : null}
    </div>
  );
}
