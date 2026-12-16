import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { apiFetch, isDevMode } from "../api";
import { FIXTURES } from "../data/deals";
import AdminTabs from "../components/AdminTabs";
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
    const lat = feature.geometry?.coordinates?.[1] ?? props.lat ?? null;
    const lng = feature.geometry?.coordinates?.[0] ?? props.lng ?? null;
    const locations =
      lat != null && lng != null
        ? [
            {
              id: props.location_id ?? props.id,
              venue_name: props.venue_name ?? "",
              address: props.address ?? "",
              lat,
              lng,
            },
          ]
        : [];
    return {
      id: props.id,
      title: props.title,
      description: props.description ?? "",
      venue_name: props.venue_name,
      category: props.category ?? "others",
      address: locations.length > 1 ? "Multiple Locations" : locations[0]?.address ?? "",
      lat: locations[0]?.lat ?? null,
      lng: locations[0]?.lng ?? null,
      locations,
      location_count: locations.length,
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

function LocationRow({ location }) {
  const coords = formatCoordinates(location.lat, location.lng);
  return (
    <div className="flex flex-wrap items-baseline gap-x-2 text-xs">
      <span className="font-semibold text-content-secondary">
        {location.venue_name || "Unnamed outlet"}
      </span>
      {location.address ? (
        <span className="text-content-muted">{location.address}</span>
      ) : null}
      {coords !== "—" ? <span className="text-content-muted">{coords}</span> : null}
    </div>
  );
}

function Detail({ label, value }) {
  return (
    <div className="min-w-0">
      <dt className="text-content-muted">{label}</dt>
      <dd className="mt-0.5 break-words text-content-secondary">{value || "—"}</dd>
    </div>
  );
}

export default function AdminDealsPage() {
  const [deals, setDeals] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("all");
  const [reloadKey, setReloadKey] = useState(0);
  const [reingestingId, setReingestingId] = useState(null);
  const [notice, setNotice] = useState(null);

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

  async function handleReingest(deal) {
    if (!deal.source_post_id) return;
    if (!window.confirm(`Re-ingest this post and replace all deals from it? This will overwrite deal data for "${deal.venue_name}".`)) return;
    setReingestingId(deal.id);
    setNotice(null);
    try {
      const res = await apiFetch(`/admin/deals/${deal.id}/reingest`, { method: "POST" });
      setNotice(`Re-ingested ${deal.venue_name}: replaced with ${res.new_deal_count} deal row(s).`);
      setReloadKey((key) => key + 1);
    } catch (e) {
      setNotice(`Re-ingest failed: ${e.message}`);
    } finally {
      setReingestingId(null);
    }
  }

  const filteredDeals = useMemo(() => {
    const q = query.trim().toLowerCase();
    return deals.filter((deal) => {
      if (status !== "all" && dealStatus(deal) !== status) return false;
      if (!q) return true;
      const locationText = (deal.locations ?? []).flatMap((loc) => [
        loc.venue_name,
        loc.address,
      ]);
      return [
        deal.title,
        deal.venue_name,
        deal.category,
        deal.address,
        deal.discount_text,
        ...locationText,
      ]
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
      <AdminTabs />

      <div className="flex items-start justify-between gap-3">
        <div>
          <h1 className="text-lg font-bold text-content">Deals management &amp; ingestion</h1>
          <p className="mt-0.5 text-xs text-content-muted">
            Review deals or run data ingestion
          </p>
        </div>
        <button
          type="button"
          className="rounded-md border border-border bg-surface px-3 py-1.5 text-xs font-medium text-content-secondary"
          onClick={() => setReloadKey((key) => key + 1)}
        >
          Refresh
        </button>
      </div>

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
      {notice ? (
        <p className="mt-2 rounded-md border border-border bg-surface px-3 py-2 text-xs text-content-secondary">
          {notice}
        </p>
      ) : null}

      {filteredDeals.length === 0 ? (
        <CenteredMessage text="No deals match this filter" />
      ) : (
        <div className="mt-3 flex flex-col gap-3">
          {filteredDeals.map((deal) => (
            <div
              key={deal.id}
              className="rounded-lg border border-border bg-card p-4"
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
                <div className="flex shrink-0 items-center gap-2">
                  {deal.source_post_id ? (
                    <button
                      type="button"
                      className="rounded-md border border-border bg-surface px-2 py-1 text-[11px] font-medium text-content-secondary disabled:opacity-50"
                      disabled={reingestingId === deal.id || isDevMode}
                      onClick={() => handleReingest(deal)}
                    >
                      {reingestingId === deal.id ? "Re-ingesting..." : "Re-ingest"}
                    </button>
                  ) : null}
                  <Link
                    to={`/admin/deals/${deal.id}/edit`}
                    className="text-xs font-medium text-primary"
                  >
                    Edit
                  </Link>
                </div>
              </div>

              <dl className="mt-3 grid grid-cols-2 gap-x-3 gap-y-2 text-xs">
                <Detail label="Category" value={deal.category} />
                <Detail
                  label="Locations"
                  value={`${deal.location_count ?? deal.locations?.length ?? 0} outlet${
                    (deal.location_count ?? deal.locations?.length ?? 0) === 1 ? "" : "s"
                  }`}
                />
                <Detail label="Discount" value={deal.discount_text} />
                <Detail label="Valid from" value={formatDateTime(deal.valid_from)} />
                <Detail label="Valid until" value={formatDateTime(deal.valid_until)} />
                <Detail
                  label="Source"
                  value={deal.source_post_url ? "Instagram" : deal.source_post_id}
                />
                <Detail label="Created" value={formatDateTime(deal.created_at)} />
                <Detail label="Updated" value={formatDateTime(deal.updated_at)} />
              </dl>

              {deal.locations?.length ? (
                <div className="mt-3">
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-content-muted">
                    Outlets
                  </p>
                  <div className="mt-1 flex flex-col gap-1">
                    {deal.locations.map((location) => (
                      <LocationRow key={location.id} location={location} />
                    ))}
                  </div>
                </div>
              ) : (
                <p className="mt-3 text-xs text-content-muted">
                  No outlet locations. This deal appears in the “no location” list.
                </p>
              )}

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
            </div>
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
