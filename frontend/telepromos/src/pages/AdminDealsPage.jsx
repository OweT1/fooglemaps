import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { apiFetch, isDevMode } from "../api";
import { FIXTURES } from "../data/deals";
import AdminTabs from "../components/AdminTabs";
import CenteredMessage from "../components/CenteredMessage";
import { LOCATIONS_PREVIEW_LIMIT, dealStatus } from "../utils/deal";

function OutletsChevron({ expanded }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      className={`h-3.5 w-3.5 shrink-0 text-content-muted transition-transform ${
        expanded ? "rotate-180" : ""
      }`}
    >
      <path strokeLinecap="round" strokeLinejoin="round" d="m6 9 6 6 6-6" />
    </svg>
  );
}

function handleOutletsBoxClick(event, canToggle, toggle) {
  if (!canToggle || event.target.closest("button, a, input, textarea, select, label")) return;
  toggle();
}

const ACTION_LABELS = {
  source_ingest: "Source ingest",
  rescrape: "Re-scrape IG",
  reextract: "Re-extract",
  reingest: "Re-ingest IG",
};

const JOB_STATUS_STYLES = {
  pending: "bg-card text-content-muted",
  running: "bg-card text-primary",
  successful: "bg-card text-success",
  partial: "bg-card text-content-secondary",
  failed: "bg-card text-danger",
  stuck: "bg-card text-danger",
};

const STATUS_FILTERS = [
  { key: "all", label: "All" },
  { key: "active", label: "Active" },
  { key: "upcoming", label: "Upcoming" },
  { key: "expired", label: "Expired" },
];

const inputClass =
  "mt-1 w-full rounded-md border border-border bg-surface px-2.5 py-1.5 text-xs text-content placeholder:text-content-muted";

function emptyLocationDraft(deal) {
  return {
    dealId: deal.id,
    venue_name: deal.venue_name ?? "",
    address: "",
    lat: "",
    lng: "",
  };
}

function normalizeLocation(location) {
  return {
    ...(location.id ? { id: location.id } : {}),
    ...(location.brand_location_id ? { brand_location_id: location.brand_location_id } : {}),
    venue_name: location.venue_name ?? null,
    address: location.address ?? null,
    lat: location.lat ?? null,
    lng: location.lng ?? null,
  };
}

function normalizeLocationDraft(draft, deal) {
  const venueName = draft.venue_name.trim() || deal.venue_name;
  const address = draft.address.trim() || null;
  const latFilled = draft.lat !== "";
  const lngFilled = draft.lng !== "";
  if (latFilled !== lngFilled) {
    throw new Error("Enter both latitude and longitude, or leave both blank");
  }
  let lat = null;
  let lng = null;
  if (latFilled) {
    lat = Number(draft.lat);
    lng = Number(draft.lng);
    if (!Number.isFinite(lat) || lat < -90 || lat > 90) {
      throw new Error("Latitude must be between -90 and 90");
    }
    if (!Number.isFinite(lng) || lng < -180 || lng > 180) {
      throw new Error("Longitude must be between -180 and 180");
    }
  }
  return { venue_name: venueName, address, lat, lng };
}

function withLocations(deal, locations) {
  return {
    ...deal,
    locations,
    location_count: locations.length,
    address: locations.length > 1 ? "Multiple Locations" : locations[0]?.address ?? null,
    lat: locations[0]?.lat ?? null,
    lng: locations[0]?.lng ?? null,
  };
}

function fixtureAdminDeals() {
  return FIXTURES.features.map((feature) => {
    const props = feature.properties;
    const lat = feature.geometry?.coordinates?.[1] ?? props.lat ?? null;
    const lng = feature.geometry?.coordinates?.[0] ?? props.lng ?? null;
    const locations =
      Array.isArray(props.locations) && props.locations.length
        ? props.locations.map((location, index) => ({
            id: location.id ?? `${props.id}-location-${index}`,
            venue_name: location.venue_name ?? props.venue_name ?? "",
            address: location.address ?? "",
            lat: location.lat ?? null,
            lng: location.lng ?? null,
          }))
        : lat != null && lng != null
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
      source_post_shortcode: props.source_post_shortcode ?? null,
      source_post_url: props.source_post_url ?? null,
      source_post_ingest_status: props.source_post_ingest_status ?? "ingested",
      source_post_caption: props.source_post_caption ?? props.description ?? "",
      source_post_raw_json: props.source_post_raw_json ?? null,
      source_post_taken_at: props.source_post_taken_at ?? null,
      source_post_location_name: props.source_post_location_name ?? props.venue_name ?? "",
      source_post_lat: props.source_post_lat ?? null,
      source_post_lng: props.source_post_lng ?? null,
      source_post_jobs: [],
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

function LocationRow({ location, onRemove, disabled }) {
  const coords = formatCoordinates(location.lat, location.lng);
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 text-xs">
      <div className="flex min-w-0 flex-wrap gap-x-2">
        <span className="font-semibold text-content-secondary">
          {location.venue_name || "Unnamed outlet"}
        </span>
        {location.address ? (
          <span className="text-content-muted">{location.address}</span>
        ) : null}
        {coords !== "—" ? <span className="text-content-muted">{coords}</span> : null}
      </div>
      <button
        type="button"
        className="shrink-0 text-[11px] font-medium text-danger disabled:opacity-50"
        disabled={disabled}
        onClick={onRemove}
      >
        Remove
      </button>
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
  const [postAction, setPostAction] = useState(null);
  const [savingLocationsId, setSavingLocationsId] = useState(null);
  const [locationDraft, setLocationDraft] = useState(null);
  const [expandedLocations, setExpandedLocations] = useState({});
  const [expandedRawJson, setExpandedRawJson] = useState({});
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

  useEffect(() => {
    if (isDevMode) return undefined;
    const active = deals.some((deal) =>
      (deal.source_post_jobs || []).some(
        (job) => job.status === "pending" || job.status === "running",
      ),
    );
    if (!active) return undefined;
    const id = setInterval(() => setReloadKey((key) => key + 1), 15000);
    return () => clearInterval(id);
  }, [deals]);

  async function handlePostAction(deal, action) {
    if (!deal.source_post_id) return;
    const actionKey = `${deal.id}:${action}`;
    const confirmMessage =
      action === "rescrape"
        ? `Queue a re-scrape of "${deal.venue_name}" from Instagram? The job updates the stored caption and post metadata only; existing deals stay unchanged until you re-extract.`
        : `Queue a re-extraction of "${deal.venue_name}" from the stored caption and post metadata? The job replaces deal data without contacting Instagram.`;
    if (!window.confirm(confirmMessage)) return;
    setPostAction(actionKey);
    setNotice(null);
    try {
      const res = await apiFetch(`/admin/deals/${deal.id}/${action}`, { method: "POST" });
      setNotice(
        `${ACTION_LABELS[action]} job queued (${String(res.id).slice(0, 8)}). The ingestion worker will pick it up shortly.`,
      );
      setReloadKey((key) => key + 1);
    } catch (e) {
      setNotice(`${ACTION_LABELS[action]} failed: ${e.message}`);
    } finally {
      setPostAction(null);
    }
  }

  function setDraftField(key, value) {
    setLocationDraft((prev) => (prev ? { ...prev, [key]: value } : prev));
    setNotice(null);
  }

  function toggleLocations(dealId) {
    setExpandedLocations((prev) => ({ ...prev, [dealId]: !prev[dealId] }));
  }

  async function saveLocations(deal, locations, successMessage) {
    setSavingLocationsId(deal.id);
    setNotice(null);
    try {
      if (isDevMode) {
        const updated = withLocations(
          deal,
          locations.map((location, index) => ({
            ...location,
            id: location.id || `dev-location-${Date.now()}-${index}`,
          })),
        );
        setDeals((prev) => prev.map((item) => (item.id === deal.id ? updated : item)));
      } else {
        const updated = await apiFetch(`/admin/deals/${deal.id}`, {
          method: "PATCH",
          body: JSON.stringify({ locations: locations.map(normalizeLocation) }),
        });
        setDeals((prev) => prev.map((item) => (item.id === deal.id ? updated : item)));
      }
      setLocationDraft(null);
      setExpandedLocations((prev) => ({
        ...prev,
        [deal.id]: locations.length > LOCATIONS_PREVIEW_LIMIT,
      }));
      setNotice(successMessage);
    } catch (e) {
      setNotice(`Location update failed: ${e.message}`);
    } finally {
      setSavingLocationsId(null);
    }
  }

  function handleRemoveLocation(deal, location) {
    const locations = (deal.locations ?? []).filter(
      (item) => String(item.id) !== String(location.id),
    );
    saveLocations(deal, locations, `Removed location from ${deal.title}`);
  }

  function handleAddLocation(deal) {
    if (!locationDraft || locationDraft.dealId !== deal.id) {
      setLocationDraft(emptyLocationDraft(deal));
      setExpandedLocations((prev) => ({ ...prev, [deal.id]: true }));
      setNotice(null);
      return;
    }
    try {
      const location = normalizeLocationDraft(locationDraft, deal);
      saveLocations(
        deal,
        [...(deal.locations ?? []), location],
        `Added location to ${deal.title}`,
      );
    } catch (e) {
      setNotice(e.message);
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
        deal.source_post_caption,
        deal.source_post_shortcode,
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
          {filteredDeals.map((deal) => {
            const locations = deal.locations ?? [];
            const locationsExpanded = !!expandedLocations[deal.id];
            const visibleLocations = locationsExpanded
              ? locations
              : locations.slice(0, LOCATIONS_PREVIEW_LIMIT);
            const sourceCaption = deal.source_post_caption || "";
            const llmCaption = sourceCaption.slice(0, 2000);
            const rawJsonExpanded = !!expandedRawJson[deal.id];
            const latestJob = deal.source_post_jobs?.[0] ?? null;
            return (
              <div
                key={deal.id}
                className="rounded-lg border border-border bg-card p-4"
              >
              <div className="min-w-0">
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
                <p className="mt-0.5 break-words text-xs text-content-secondary">
                  {deal.venue_name}
                </p>
              </div>
              <div className="mt-3 flex flex-wrap items-center justify-end gap-2">
                {deal.source_post_id ? (
                  <>
                    <button
                      type="button"
                      className="rounded-md border border-border bg-surface px-2 py-1 text-[11px] font-medium text-content-secondary disabled:opacity-50"
                      disabled={postAction || isDevMode}
                      onClick={() => handlePostAction(deal, "rescrape")}
                    >
                      {postAction === `${deal.id}:rescrape` ? "Queueing..." : "Re-scrape from IG"}
                    </button>
                    <button
                      type="button"
                      className="rounded-md border border-border bg-surface px-2 py-1 text-[11px] font-medium text-content-secondary disabled:opacity-50"
                      disabled={postAction || isDevMode}
                      onClick={() => handlePostAction(deal, "reextract")}
                    >
                      {postAction === `${deal.id}:reextract` ? "Queueing..." : "Re-extract from stored info"}
                    </button>
                  </>
                ) : null}
                <Link
                  to={`/admin/deals/${deal.id}/edit`}
                  className="text-xs font-medium text-primary"
                >
                  Edit
                </Link>
              </div>

              <dl className="mt-3 grid grid-cols-2 gap-x-3 gap-y-2 text-xs">
                <Detail label="Extracted brand" value={deal.brand_name} />
                <Detail label="Extracted category" value={deal.category} />
                <Detail
                  label="Extracted locations"
                  value={`${deal.location_count ?? deal.locations?.length ?? 0} outlet${
                    (deal.location_count ?? deal.locations?.length ?? 0) === 1 ? "" : "s"
                  }`}
                />
                <Detail label="Extracted discount" value={deal.discount_text} />
                <Detail label="Extracted valid from" value={formatDateTime(deal.valid_from)} />
                <Detail label="Extracted valid until" value={formatDateTime(deal.valid_until)} />
                <Detail label="Extracted description" value={deal.description} />
                <Detail label="Extracted terms" value={deal.terms} />
                <Detail
                  label="IG source"
                  value={deal.source_post_url ? "Instagram" : deal.source_post_id}
                />
                <Detail label="Created" value={formatDateTime(deal.created_at)} />
                <Detail label="Updated" value={formatDateTime(deal.updated_at)} />
              </dl>

              {deal.source_post_id ? (
                <div className="mt-3 rounded-lg border border-border bg-surface p-3 text-xs">
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="text-[11px] font-semibold uppercase tracking-wide text-content-muted">
                        IG post / LLM input
                      </p>
                      <div className="mt-1 flex flex-wrap items-center gap-2">
                        {deal.source_post_url ? (
                          <a
                            href={deal.source_post_url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-[11px] font-medium text-primary"
                          >
                            {deal.source_post_shortcode || "Instagram post"}
                          </a>
                        ) : (
                          <span className="text-[11px] text-content-muted">
                            {deal.source_post_shortcode || "—"}
                          </span>
                        )}
                        {deal.source_post_ingest_status ? (
                          <span className="rounded-full bg-card px-2 py-0.5 text-[10px] font-semibold uppercase text-content-secondary">
                            {deal.source_post_ingest_status}
                          </span>
                        ) : null}
                      </div>
                    </div>
                    <div className="flex shrink-0 items-center gap-3">
                      <Link to="/admin/ingestion" className="text-[11px] font-medium text-primary">
                        All jobs
                      </Link>
                      {deal.source_post_raw_json ? (
                        <button
                          type="button"
                          className="text-[11px] font-medium text-content-secondary"
                          onClick={() =>
                            setExpandedRawJson((prev) => ({
                              ...prev,
                              [deal.id]: !prev[deal.id],
                            }))
                          }
                        >
                          {rawJsonExpanded ? "Hide IG raw payload" : "Show IG raw payload"}
                        </button>
                      ) : null}
                    </div>
                  </div>
                  <p className="mt-2 text-[11px] font-semibold uppercase tracking-wide text-content-muted">
                    IG caption / description (sent to LLM)
                  </p>
                  <p className="mt-1 whitespace-pre-wrap break-words text-content-secondary">
                    {llmCaption || "No stored caption for this post."}
                  </p>
                  {sourceCaption.length > 2000 ? (
                    <p className="mt-1 text-[11px] text-content-muted">
                      Caption truncated to 2000 characters for extraction.
                    </p>
                  ) : null}
                  <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-2">
                    <Detail label="IG shortcode" value={deal.source_post_shortcode} />
                    <Detail label="IG location" value={deal.source_post_location_name} />
                    <Detail
                      label="IG coordinates"
                      value={formatCoordinates(deal.source_post_lat, deal.source_post_lng)}
                    />
                    <Detail label="IG taken at" value={formatDateTime(deal.source_post_taken_at)} />
                    <Detail label="IG ingest status" value={deal.source_post_ingest_status} />
                    <Detail
                      label="IG dedupe"
                      value={
                        deal.source_post_dedupe_confidence || deal.source_post_dedupe_reason
                          ? `${deal.source_post_dedupe_confidence || "—"}: ${
                              deal.source_post_dedupe_reason || "no reason"
                            }`
                          : null
                      }
                    />
                  </dl>
                  {rawJsonExpanded && deal.source_post_raw_json ? (
                    <pre className="mt-2 max-h-64 overflow-auto rounded-md bg-card p-2 text-[11px] whitespace-pre-wrap break-words text-content-secondary">
                      {JSON.stringify(deal.source_post_raw_json, null, 2)}
                    </pre>
                  ) : null}
                  {latestJob ? (
                    <div className="mt-2 flex flex-wrap items-center gap-2 border-t border-border pt-2 text-[11px]">
                      <span className="font-semibold uppercase text-content-muted">Latest job</span>
                      <span className="font-medium text-content-secondary">
                        {ACTION_LABELS[latestJob.action] || latestJob.action || "Source ingest"}
                      </span>
                      <span
                        className={`rounded-full px-2 py-0.5 font-semibold uppercase ${
                          JOB_STATUS_STYLES[latestJob.status] || JOB_STATUS_STYLES.pending
                        }`}
                      >
                        {latestJob.status}
                      </span>
                      {latestJob.error ? (
                        <span className="w-full break-words text-danger">{latestJob.error}</span>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              ) : null}

              <div className="mt-3 flex flex-col gap-2">
                <div className="flex items-center justify-between gap-3">
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-content-muted">
                    Outlets ({locations.length})
                  </p>
                  <button
                    type="button"
                    className="shrink-0 rounded-md border border-border bg-surface px-2 py-1 text-[11px] font-medium text-content-secondary disabled:opacity-50"
                    disabled={savingLocationsId === deal.id}
                    onClick={() => handleAddLocation(deal)}
                  >
                    {locationDraft?.dealId === deal.id ? "Save location" : "Add location"}
                  </button>
                </div>

                <div
                  className={`rounded-lg border border-border bg-surface p-3 ${
                    locations.length > LOCATIONS_PREVIEW_LIMIT ? "cursor-pointer" : ""
                  }`}
                  onClick={(event) =>
                    handleOutletsBoxClick(
                      event,
                      locations.length > LOCATIONS_PREVIEW_LIMIT,
                      () => toggleLocations(deal.id),
                    )
                  }
                >
                  {locations.length > LOCATIONS_PREVIEW_LIMIT ? (
                    <button
                      type="button"
                      className="self-start rounded p-0.5"
                      aria-expanded={locationsExpanded}
                      aria-label={locationsExpanded ? "Collapse outlets" : "Expand outlets"}
                      onClick={() => toggleLocations(deal.id)}
                    >
                      <OutletsChevron expanded={locationsExpanded} />
                    </button>
                  ) : (
                    <div className="self-start p-0.5">
                      <OutletsChevron expanded />
                    </div>
                  )}
                  <div className="mt-2">
                  {locationDraft?.dealId === deal.id ? (
                    <div className="rounded-md border border-border bg-card p-2.5">
                      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                        <label className="block">
                          <span className="text-[11px] font-semibold text-content-muted">
                            Venue
                          </span>
                          <input
                            className={inputClass}
                            value={locationDraft.venue_name}
                            onChange={(event) => setDraftField("venue_name", event.target.value)}
                          />
                        </label>
                        <label className="block">
                          <span className="text-[11px] font-semibold text-content-muted">
                            Address
                          </span>
                          <input
                            className={inputClass}
                            value={locationDraft.address}
                            onChange={(event) => setDraftField("address", event.target.value)}
                          />
                        </label>
                        <label className="block">
                          <span className="text-[11px] font-semibold text-content-muted">
                            Latitude
                          </span>
                          <input
                            type="number"
                            className={inputClass}
                            value={locationDraft.lat}
                            onChange={(event) => setDraftField("lat", event.target.value)}
                            min={-90}
                            max={90}
                            step="any"
                          />
                        </label>
                        <label className="block">
                          <span className="text-[11px] font-semibold text-content-muted">
                            Longitude
                          </span>
                          <input
                            type="number"
                            className={inputClass}
                            value={locationDraft.lng}
                            onChange={(event) => setDraftField("lng", event.target.value)}
                            min={-180}
                            max={180}
                            step="any"
                          />
                        </label>
                      </div>
                      <div className="mt-2 flex items-center justify-between gap-3">
                        <p className="text-[11px] text-content-muted">
                          Leave coordinates blank for a no-location outlet.
                        </p>
                        <button
                          type="button"
                          className="text-[11px] font-medium text-content-secondary"
                          onClick={() => setLocationDraft(null)}
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  ) : null}

                  {locations.length ? (
                    <div className={`flex flex-col gap-2 ${locationDraft?.dealId === deal.id ? "mt-2" : ""}`}>
                      {visibleLocations.map((location) => (
                        <LocationRow
                          key={location.id}
                          location={location}
                          disabled={savingLocationsId === deal.id}
                          onRemove={() => handleRemoveLocation(deal, location)}
                        />
                      ))}
                    </div>
                  ) : (
                    <p className={`text-xs text-content-muted ${locationDraft?.dealId === deal.id ? "mt-2" : ""}`}>
                      No outlet locations. This deal appears in the “no location” list.
                    </p>
                  )}
                  </div>
                </div>
              </div>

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
            );
          })}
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
