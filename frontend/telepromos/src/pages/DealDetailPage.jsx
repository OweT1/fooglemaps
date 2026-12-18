import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { apiFetch, isDevMode } from "../api";
import DealBadge from "../components/DealBadge";
import BookmarkButton from "../components/BookmarkButton";
import CenteredMessage from "../components/CenteredMessage";
import { useDeals } from "../context/DealsContext";
import { LOCATIONS_PREVIEW_LIMIT, dealDuration, dealStatus, startsIn } from "../utils/deal";
import { openExternal, useBackButton } from "../telegram/webApp";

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

export default function DealDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { getDeal } = useDeals();
  const [deal, setDeal] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [showAllLocations, setShowAllLocations] = useState(false);

  useBackButton(
    useCallback(() => {
      navigate(-1);
    }, [navigate]),
  );

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const data = isDevMode
          ? getDeal(id)
          : await apiFetch(`/deals/${id}`);
        if (cancelled) return;
        if (!data) setError("Deal not found");
        else {
          setDeal(data);
          setShowAllLocations(false);
        }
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
  }, [id, getDeal]);

  if (loading) return <CenteredMessage text="Loading deal..." />;
  if (error) {
    return (
      <CenteredMessage text={error}>
        <button
          className="text-xs text-primary font-medium"
          onClick={() => navigate("/deals")}
        >
          Back to deals
        </button>
      </CenteredMessage>
    );
  }

  const status = dealStatus(deal);
  const statusLabel =
    status === "active" ? "Active" : status === "upcoming" ? startsIn(deal) : "Expired";
  const tint = status === "active" ? "--color-success" : "--color-primary";
  const mappableLocations = (deal.locations || []).filter((loc) => loc.lat != null && loc.lng != null);
  const hasMappableLocation = mappableLocations.length > 0 || (deal.lat != null && deal.lng != null);
  const totalLocationCount = deal.locations?.length || (hasMappableLocation ? 1 : 0);
  const canToggleLocations = (deal.locations?.length ?? 0) > LOCATIONS_PREVIEW_LIMIT;
  const visibleLocations = showAllLocations
    ? deal.locations || []
    : (deal.locations || []).slice(0, LOCATIONS_PREVIEW_LIMIT);

  return (
    <div className="px-4 pt-4 pb-8">
      <button
        className="mb-3 text-sm text-content-secondary"
        onClick={() => navigate(-1)}
      >
        <span className="font-medium text-primary">&lt;</span> Back
      </button>

      <div className="flex items-start gap-4">
        <DealBadge deal={deal} />
        <div className="flex-1 min-w-0">
          <h1 className="text-lg font-bold text-content leading-snug">{deal.title}</h1>
          <p className="mt-0.5 text-sm text-content-secondary">{deal.venue_name}</p>
          {totalLocationCount > 1 ? (
            <p className="text-xs text-content-muted">Multiple Locations</p>
          ) : deal.address ? (
            <p className="text-xs text-content-muted">{deal.address}</p>
          ) : null}
        </div>
        <BookmarkButton deal={deal} className="mt-0.5 shrink-0" />
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <span
          className="inline-flex self-start text-xs font-medium px-2.5 py-1 rounded-md"
          style={{
            color: status === "expired" ? "var(--color-text-muted)" : `var(${tint})`,
            background:
              status === "expired"
                ? "transparent"
                : `color-mix(in srgb, var(${tint}) 12%, transparent)`,
          }}
        >
          {statusLabel}
        </span>
        <Link
          to={`/map?deal=${encodeURIComponent(deal.id)}`}
          className="inline-flex items-center rounded-md border border-border bg-surface px-2.5 py-1 text-xs font-medium text-content-secondary"
        >
          {totalLocationCount > 1 ? "Show outlets on map" : "Show on map"}
        </Link>
      </div>

      {deal.description ? (
        <p className="mt-4 text-sm text-content-secondary leading-relaxed">
          {deal.description}
        </p>
      ) : null}

      {deal.locations?.length > 1 ? (
        <section className="mt-5 flex flex-col gap-2">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-xs font-semibold uppercase tracking-wide text-content-muted">
              Outlets ({deal.locations.length})
            </h2>
            <Link
              to={`/map?deal=${encodeURIComponent(deal.id)}`}
              className="shrink-0 text-xs font-medium text-primary"
            >
              Show all on map
            </Link>
          </div>
          <div
            className={`flex flex-col gap-2 rounded-lg border border-border bg-card p-3 ${
              canToggleLocations ? "cursor-pointer" : ""
            }`}
            onClick={(event) =>
              handleOutletsBoxClick(event, canToggleLocations, () =>
                setShowAllLocations((visible) => !visible),
              )
            }
          >
            {canToggleLocations ? (
              <button
                type="button"
                className="self-start rounded p-0.5"
                aria-expanded={showAllLocations}
                aria-label={showAllLocations ? "Collapse outlets" : "Expand outlets"}
                onClick={() => setShowAllLocations((visible) => !visible)}
              >
                <OutletsChevron expanded={showAllLocations} />
              </button>
            ) : (
              <div className="self-start p-0.5">
                <OutletsChevron expanded />
              </div>
            )}
            {visibleLocations.map((loc) => {
              const mapsQuery =
                [loc.venue_name || deal.venue_name, loc.address].filter(Boolean).join(" ") ||
                (loc.lat != null && loc.lng != null ? `${loc.lat},${loc.lng}` : "");
              const mapsUrl = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(mapsQuery)}`;
              return (
                <div
                  key={loc.id || `${loc.lat}-${loc.lng}-${loc.address}`}
                  className="rounded-lg border border-border bg-surface px-3 py-2.5"
                >
                  <div className="flex items-start justify-between gap-3">
                    <Link
                      to={`/map?deal=${encodeURIComponent(deal.id)}${loc.id ? `&loc=${encodeURIComponent(loc.id)}` : ""}`}
                      className="min-w-0 flex-1"
                    >
                      <p className="text-sm font-medium text-content">{loc.venue_name || deal.venue_name}</p>
                      {loc.address ? <p className="mt-0.5 text-xs text-content-muted">{loc.address}</p> : null}
                    </Link>
                    <button
                      type="button"
                      className="shrink-0 rounded-md border border-border bg-card px-2 py-1 text-[11px] font-medium text-primary"
                      onClick={() => openExternal(mapsUrl)}
                    >
                      Directions
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      ) : null}

      <section className="mt-5 flex flex-col gap-2">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-content-muted">
          Validity
        </h2>
        <div className="flex items-center justify-between border border-border rounded-lg bg-card px-3 py-2.5">
          <span>{dealDuration(deal)}</span>
        </div>
      </section>

      {deal.terms ? (
        <section className="mt-5 flex flex-col gap-2">
          <h2 className="text-xs font-semibold uppercase tracking-wide text-content-muted">
            Terms
          </h2>
          <p className="text-sm text-content-secondary leading-relaxed">{deal.terms}</p>
        </section>
      ) : null}

      {deal.source_post_url ? (
        <button
          className="mt-5 w-full rounded-md px-4 py-3 text-sm font-semibold"
          style={{
            color: "var(--color-on-primary)",
            background: "var(--color-primary)",
          }}
          onClick={() => openExternal(deal.source_post_url)}
        >
          View source post
        </button>
      ) : null}

      {isDevMode ? (
        <p className="mt-4 text-[11px] text-center text-content-muted">
          Dev mode: showing fixture data
        </p>
      ) : null}
    </div>
  );
}