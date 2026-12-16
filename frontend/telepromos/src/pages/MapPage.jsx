import { Component, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { MapContainer, TileLayer, Marker, useMap } from "react-leaflet";
import MarkerClusterGroupDefault from "react-leaflet-cluster";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useDeals } from "../context/DealsContext";
import { useBookmarks } from "../context/BookmarksContext";
import CenteredMessage from "../components/CenteredMessage";
import BookmarkButton from "../components/BookmarkButton";
import {
  DEAL_CATEGORIES,
  categoryMeta,
  dealStatus,
  formatDate,
  timeLabel,
} from "../utils/deal";

const MarkerClusterGroup =
  MarkerClusterGroupDefault.default || MarkerClusterGroupDefault;
const SINGAPORE = [1.3521, 103.8198];

function isInSingapore(lat, lng) {
  if (lat == null || lng == null) return false;
  return lat >= 1.13 && lat <= 1.47 && lng >= 103.6 && lng <= 104.1;
}

function mentionsMalaysia(deal) {
  return [deal.address, deal.location_address].some((value) =>
    String(value || "").toLowerCase().includes("malaysia"),
  );
}

function statusMeta(deal) {
  const status = dealStatus(deal);
  if (status === "upcoming") {
    return {
      key: status,
      label: "Upcoming",
      color: "var(--color-category-new-openings)",
      soft: "color-mix(in srgb, var(--color-category-new-openings) 14%, transparent)",
    };
  }
  if (status === "expired") {
    return {
      key: status,
      label: "Expired",
      color: "var(--color-text-muted)",
      soft: "color-mix(in srgb, var(--color-text-muted) 14%, transparent)",
    };
  }
  const urgent =
    !!deal.valid_until &&
    new Date(deal.valid_until).getTime() - Date.now() < 3 * 86_400_000;
  return {
    key: status,
    label: "Active",
    color: urgent ? "var(--color-negative)" : "var(--color-success)",
    soft: urgent
      ? "color-mix(in srgb, var(--color-negative) 14%, transparent)"
      : "color-mix(in srgb, var(--color-success) 14%, transparent)",
  };
}

function markerIcon(deal, selected, bookmarked) {
  const category = categoryMeta(deal);
  const status = dealStatus(deal);
  const color = `var(${category.color})`;
  const upcoming = status === "upcoming";
  const size = selected ? 40 : 34;
  const iconSize = selected ? 18 : 15;
  return L.divIcon({
    className: "deal-marker",
    html: `<div class="deal-pin${upcoming ? " is-upcoming" : ""}${selected ? " is-selected" : ""}" style="--pin-color:${color};--pin-size:${size}px;--pin-icon:${iconSize}px">
      <span class="deal-pin-icon">${category.icon}</span>
      ${bookmarked ? '<span class="deal-pin-bookmark"><svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M6 3h12a1 1 0 0 1 1 1v16.5l-7-4-7 4V4a1 1 0 0 1 1-1Z"/></svg></span>' : ""}
      ${upcoming ? '<span class="deal-pin-dot"></span>' : ""}
    </div>`,
    iconSize: [size, size + 10],
    iconAnchor: [size / 2, size + 8],
    popupAnchor: [0, -size],
  });
}

function clusterIcon(cluster) {
  const size = 38;
  return L.divIcon({
    className: "deal-marker",
    html: `<div class="deal-cluster">${cluster.getChildCount()}</div>`,
    iconSize: [size, size],
    iconAnchor: [size / 2, size / 2],
  });
}

class MapErrorBoundary extends Component {
  state = { hasError: false };

  static getDerivedStateFromError() {
    return { hasError: true };
  }

  componentDidCatch(error, info) {
    console.error("Map render failed", error, info);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex h-full w-full flex-col items-center justify-center gap-3 px-6 text-center">
          <p className="text-sm font-semibold text-content">
            Map couldn't load
          </p>
          <p className="max-w-xs text-xs text-content-muted">
            Please try again. Your deals are still available in the list.
          </p>
          <button
            type="button"
            className="rounded-md bg-primary px-3 py-2 text-xs font-semibold text-primary-on"
            onClick={() => this.setState({ hasError: false })}
          >
            Retry map
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

function MapController({ selected, fitToken, bounds, fitAllLocations }) {
  const map = useMap();
  useEffect(() => {
    if (fitAllLocations) return;
    if (selected?.lat != null && selected?.lng != null) {
      map.panTo([selected.lat, selected.lng], { animate: true });
    }
  }, [map, selected?.id, selected?.location_id, fitAllLocations]);
  useEffect(() => {
    if (!fitToken || !bounds || bounds.length === 0) return;
    if (bounds.length === 1) {
      map.setView(bounds[0], 15, { animate: true });
    } else {
      map.fitBounds(bounds, { padding: [40, 40], maxZoom: 15 });
    }
  }, [fitToken]); // eslint-disable-line
  return null;
}

function PreviewSheet({ deal, onClose }) {
  const navigate = useNavigate();
  const [copied, setCopied] = useState(false);
  if (!deal) return null;
  const category = categoryMeta(deal);
  const status = statusMeta(deal);
  const accent = `var(${category.color})`;
  const timing = timeLabel(deal);
  const mapsUrl = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(
    [deal.venue_name, deal.address].filter(Boolean).join(" "),
  )}`;
  const shareUrl = `${window.location.origin}${window.location.pathname}#/map?deal=${encodeURIComponent(deal.id)}`;

  async function share() {
    const text = `${deal.title} @ ${deal.venue_name}`;
    try {
      if (navigator.share) {
        await navigator.share({ title: deal.title, text, url: shareUrl });
        return;
      }
    } catch {
      setCopied(false);
    }
    try {
      await navigator.clipboard.writeText(shareUrl);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="map-preview" role="dialog" aria-label="Deal preview">
      <div className="map-preview-handle" />
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span
              className="category-chip"
              style={{
                color: accent,
                background: `color-mix(in srgb, ${accent} 16%, transparent)`,
              }}
            >
              {category.icon} {category.label}
            </span>
            <span
              className="status-pill"
              style={{ color: status.color, background: status.soft }}
            >
              {status.label}
            </span>
          </div>
          <h3 className="mt-2 text-sm font-extrabold leading-tight text-content">
            {deal.title}
          </h3>
          <p className="mt-0.5 text-xs font-semibold text-content-secondary">
            {deal.venue_name}
          </p>
          {(deal.location_address || deal.address) ? (
            <p className="mt-1 text-[11px] text-content-muted">
              {deal.location_address || deal.address}
            </p>
          ) : null}
        </div>
        <div className="flex shrink-0 flex-col items-end gap-2">
          <span
            className="status-pill"
            style={{ color: status.color, background: status.soft }}
          >
            {timing}
          </span>
          <button
            type="button"
            className="text-xs text-content-muted"
            onClick={onClose}
            aria-label="Close preview"
          >
            ✕
          </button>
        </div>
      </div>

      <div className="mt-3 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-content-secondary">
        {deal.discount_text ? (
          <span className="font-semibold" style={{ color: accent }}>
            {deal.discount_text}
          </span>
        ) : null}
        {deal.valid_from ? (
          <span>From {formatDate(deal.valid_from)}</span>
        ) : null}
        {deal.valid_until ? (
          <span>Until {formatDate(deal.valid_until)}</span>
        ) : (
          <span>Ongoing</span>
        )}
      </div>

      <div className="mt-4 flex gap-2">
        <button
          type="button"
          className="flex-1 rounded-md bg-primary px-3 py-2 text-xs font-semibold text-primary-on"
          onClick={() => navigate(`/deal/${deal.id}`)}
        >
          View details
        </button>
        <a
          className="rounded-md border border-border px-3 py-2 text-xs font-semibold text-content-secondary"
          href={mapsUrl}
          target="_blank"
          rel="noreferrer"
        >
          Directions
        </a>
        <button
          type="button"
          className="rounded-md border border-border px-3 py-2 text-xs font-semibold text-content-secondary"
          onClick={share}
        >
          {copied ? "Copied" : "Share"}
        </button>
        <BookmarkButton
          deal={deal}
          size={16}
          className="border border-border p-2"
        />
      </div>
      {deal.source_post_url ? (
        <a
          className="mt-2 inline-block text-[11px] font-semibold text-primary underline"
          href={deal.source_post_url}
          target="_blank"
          rel="noreferrer"
        >
          View source post
        </a>
      ) : null}
    </div>
  );
}

function NoLocationSheet({ deals, onClose }) {
  return (
    <div
      className="map-preview"
      role="dialog"
      aria-label="Deals without a location"
    >
      <div className="map-preview-handle" />
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 className="text-sm font-extrabold text-content">
            Deals without a location
          </h3>
          <p className="mt-0.5 text-[11px] text-content-muted">
            {deals.length} deal{deals.length === 1 ? "" : "s"} not shown on the map
          </p>
        </div>
        <button
          type="button"
          className="text-xs text-content-muted"
          onClick={onClose}
          aria-label="Close list"
        >
          ✕
        </button>
      </div>
      <div className="mt-3 flex max-h-[45vh] flex-col overflow-y-auto overscroll-contain">
        {deals.length > 0 ? (
          deals.map((deal) => <NoLocationRow key={deal.id} deal={deal} />)
        ) : (
          <p className="py-6 text-center text-xs text-content-muted">
            No deals without a location match this filter.
          </p>
        )}
      </div>
    </div>
  );
}

function NoLocationRow({ deal }) {
  const category = categoryMeta(deal);
  const status = statusMeta(deal);
  const accent = `var(${category.color})`;
  return (
    <Link
      to={`/deal/${deal.id}`}
      className="flex items-center gap-3 border-b border-border py-3 last:border-b-0"
    >
      <span
        className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-sm"
        style={{ background: `color-mix(in srgb, ${accent} 14%, transparent)`, color: accent }}
      >
        {category.icon}
      </span>
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-semibold text-content">{deal.title}</p>
        <p className="mt-0.5 truncate text-xs text-content-secondary">{deal.venue_name}</p>
      </div>
      <span className="status-pill shrink-0" style={{ color: status.color, background: status.soft }}>
        {status.label}
      </span>
    </Link>
  );
}

export default function MapPage() {
  const { deals, loading } = useDeals();
  const { ids } = useBookmarks();
  const [searchParams, setSearchParams] = useSearchParams();
  const [filter] = useState("active"); // active | all
  const [bookmarkedOnly, setBookmarkedOnly] = useState(false);
  const [selectedCategories, setSelectedCategories] = useState(
    () => new Set(DEAL_CATEGORIES.map((c) => c.key)),
  );
  const [fitToken, setFitToken] = useState(0);
  const [locating, setLocating] = useState(false);
  const [showNoLocation, setShowNoLocation] = useState(false);

  const selectedId = searchParams.get("deal");
  const selectedLocationId = searchParams.get("loc");

  const visibleDeals = useMemo(
    () =>
      deals.filter((deal) => {
        if (deal.lat == null || deal.lng == null) return false;
        if (!isInSingapore(deal.lat, deal.lng) || mentionsMalaysia(deal)) return false;
        const status = dealStatus(deal);
        if (status === "expired") return false;
        const forceShow = selectedId && String(deal.id) === String(selectedId);
        if (forceShow) return true;
        if (filter !== "all" && status !== filter) return false;
        if (!selectedCategories.has(deal.category || "others")) return false;
        if (bookmarkedOnly && !ids.has(String(deal.id))) return false;
        return true;
      }),
    [deals, filter, selectedCategories, bookmarkedOnly, ids, selectedId],
  );

  const noLocationDeals = useMemo(
    () =>
      deals.filter((deal) => {
        if (deal.lat != null && deal.lng != null) return false;
        if (mentionsMalaysia(deal)) return false;
        const status = dealStatus(deal);
        if (status === "expired") return false;
        if (filter !== "all" && status !== filter) return false;
        if (!selectedCategories.has(deal.category || "others")) return false;
        if (bookmarkedOnly && !ids.has(String(deal.id))) return false;
        return true;
      }),
    [deals, filter, selectedCategories, bookmarkedOnly, ids],
  );

  const visibleCounts = useMemo(() => {
    const dealIds = new Set(visibleDeals.map((deal) => String(deal.id)));
    return { deals: dealIds.size, outlets: visibleDeals.length };
  }, [visibleDeals]);

  const selected = useMemo(
    () =>
      visibleDeals.find((deal) =>
        selectedLocationId
          ? String(deal.location_id) === String(selectedLocationId)
          : String(deal.id) === String(selectedId),
      ) ??
      deals.find(
        (deal) =>
          (selectedLocationId
            ? String(deal.location_id) === String(selectedLocationId)
            : String(deal.id) === String(selectedId)) &&
          dealStatus(deal) !== "expired",
      ) ??
      null,
    [visibleDeals, deals, selectedId, selectedLocationId],
  );

  const highlightedDealId = selectedLocationId ? null : selectedId;
  const markers = useMemo(
    () =>
      visibleDeals.map((deal) => {
        const highlighted = selectedLocationId
          ? String(deal.location_id) === String(selectedLocationId)
          : String(deal.id) === String(highlightedDealId);
        return {
          ...deal,
          highlighted,
          icon: markerIcon(deal, highlighted, ids.has(String(deal.id))),
        };
      }),
    [visibleDeals, selectedId, selectedLocationId, highlightedDealId, ids],
  );
  const selectedDealPoints = useMemo(() => {
    if (!selectedId || selectedLocationId) return null;
    const pts = visibleDeals.filter((d) => String(d.id) === String(selectedId));
    return pts.length ? pts.map((d) => [d.lat, d.lng]) : null;
  }, [visibleDeals, selectedId, selectedLocationId]);

  const bounds = useMemo(() => {
    if (selectedDealPoints?.length) return selectedDealPoints;
    const pts = visibleDeals;
    return pts.map((d) => [d.lat, d.lng]);
  }, [visibleDeals, selectedDealPoints]);

  useEffect(() => {
    document.querySelectorAll(".leaflet-container").forEach((el) => {
      el.style.height = "100%";
      el.style.width = "100%";
    });
  }, [markers.length, selected?.id]);

  useEffect(() => {
    if (!selectedDealPoints || selectedDealPoints.length === 0) return;
    // fit to all outlets for a deal when opened via "Show on map" (no loc param)
    setFitToken((t) => t + 1);
  }, [selectedId, selectedLocationId, selectedDealPoints?.length]);

  function selectDeal(deal) {
    setShowNoLocation(false);
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      next.set("deal", String(deal.id));
      if (deal.location_id) next.set("loc", String(deal.location_id));
      else next.delete("loc");
      return next;
    });
  }

  function clearSelection() {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      next.delete("deal");
      next.delete("loc");
      return next;
    });
  }

  function openNoLocation() {
    clearSelection();
    setShowNoLocation(true);
  }

  function toggleCategory(key) {
    setSelectedCategories((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      if (next.size === 0) return new Set(DEAL_CATEGORIES.map((c) => c.key)); // avoid empty trap
      return next;
    });
  }

  function locateMe() {
    if (!navigator.geolocation) return;
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLocating(false);
        // pan via fake selected-like mechanism: set fitToken and use map instance through bounds hack not ideal;
        // easier: store user location in URL? no. We'll use a small event: dispatch custom.
        window.dispatchEvent(
          new CustomEvent("telepromos:locate", {
            detail: { lat: pos.coords.latitude, lng: pos.coords.longitude },
          }),
        );
      },
      () => setLocating(false),
      { enableHighAccuracy: true, timeout: 8000 },
    );
  }

  return (
    <div className="map-page relative w-full">
      {loading ? (
        <CenteredMessage text="Loading map..." />
      ) : (
        <>
          <MapErrorBoundary>
            <MapContainer
              center={SINGAPORE}
              zoom={11}
              scrollWheelZoom={false}
              className="h-full w-full z-0"
            >
              <TileLayer
                attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
                url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
              />
              <MapController
                selected={selected}
                fitToken={fitToken}
                bounds={bounds}
                fitAllLocations={!!selectedDealPoints?.length}
              />
              <LocateListener />
              <MarkerClusterGroup
                chunkedLoading
                maxClusterRadius={48}
                spiderfyOnMaxZoom
                showCoverageOnHover={false}
                iconCreateFunction={clusterIcon}
              >
                {markers.map((deal) => (
                  <Marker
                    key={deal.location_id || deal.id}
                    position={[deal.lat, deal.lng]}
                    icon={deal.icon}
                    eventHandlers={{ click: () => selectDeal(deal) }}
                  />
                ))}
              </MarkerClusterGroup>
            </MapContainer>

            <div className="map-overlay absolute left-3 right-3 top-3 z-[500]">
              <div className="map-panel rounded-xl border border-border bg-card p-2 shadow-md">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <button
                      type="button"
                      className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-bold shadow-md transition-colors ${
                        bookmarkedOnly
                          ? "border-primary bg-primary text-primary-on"
                          : "border-primary/25 bg-card text-content"
                      }`}
                      aria-pressed={bookmarkedOnly}
                      onClick={() => setBookmarkedOnly((v) => !v)}
                      aria-label={bookmarkedOnly ? "Show all deals" : "Show saved deals"}
                    >
                      <svg className={`h-3.5 w-3.5 ${bookmarkedOnly ? "" : "text-primary"}`} viewBox="0 0 24 24" fill={bookmarkedOnly ? "currentColor" : "none"} stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
                        <path strokeLinecap="round" strokeLinejoin="round" d="M17.593 3.322c1.1.128 1.907 1.077 1.907 2.185V21L12 17.25 4.5 21V5.507c0-1.108.806-2.057 1.907-2.185a48.507 48.507 0 0 1 11.186 0Z" />
                      </svg>
                      <span>Saved</span>
                    </button>
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5">
                    <button
                      type="button"
                      className="inline-flex items-center rounded-lg border border-border bg-card px-3 py-2 text-xs font-bold text-content shadow-md"
                      onClick={() => setFitToken((n) => n + 1)}
                    >
                      Fit
                    </button>
                    <button
                      type="button"
                      className="inline-flex items-center rounded-lg border border-border bg-card px-3 py-2 text-xs font-bold text-content shadow-md"
                      onClick={locateMe}
                    >
                      {locating ? "Locating..." : "Near me"}
                    </button>
                    <span className="ml-1 whitespace-nowrap text-right text-[11px] font-bold text-content-muted">
                      {visibleCounts.deals} deals across {visibleCounts.outlets} outlets
                    </span>
                  </div>
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {DEAL_CATEGORIES.map((cat) => {
                    const active = selectedCategories.has(cat.key);
                    return (
                      <button
                        key={cat.key}
                        type="button"
                        className="inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-semibold"
                        style={{
                          borderColor: active
                            ? `var(${cat.color})`
                            : "var(--color-border)",
                          color: active
                            ? `var(${cat.color})`
                            : "var(--color-text-muted)",
                          background: active
                            ? `color-mix(in srgb, var(${cat.color}) 12%, transparent)`
                            : "transparent",
                        }}
                        onClick={() => toggleCategory(cat.key)}
                      >
                        <span
                          className="inline-block h-2 w-2 rounded-full"
                          style={{
                            background: `var(${cat.color})`,
                            opacity: active ? 1 : 0.35,
                          }}
                        />
                        {cat.label}
                      </button>
                    );
                  })}
                </div>
                {noLocationDeals.length > 0 ? (
                  <button
                    type="button"
                    className="mt-2 flex w-full items-center justify-between rounded-lg bg-surface-tertiary px-2.5 py-1.5 text-[11px] font-semibold text-content-secondary"
                    onClick={openNoLocation}
                  >
                    <span>Deals without location</span>
                    <span className="text-primary">
                      {noLocationDeals.length} · View list
                    </span>
                  </button>
                ) : null}
              </div>
            </div>

            {visibleDeals.length === 0 ? (
              <div className="absolute inset-x-0 top-28 z-[500] px-4">
                <div className="rounded-lg border border-border bg-card px-4 py-3 text-center text-xs text-content-muted shadow-sm">
                  {noLocationDeals.length > 0
                    ? "No mapped deals match this filter. Check the no-location list."
                    : "No deals match this filter."}
                </div>
              </div>
            ) : null}

            {showNoLocation ? (
              <NoLocationSheet
                deals={noLocationDeals}
                onClose={() => setShowNoLocation(false)}
              />
            ) : (
              <PreviewSheet deal={selected} onClose={clearSelection} />
            )}
          </MapErrorBoundary>
        </>
      )}
    </div>
  );
}

function LocateListener() {
  const map = useMap();
  useEffect(() => {
    function onLocate(e) {
      const { lat, lng } = e.detail || {};
      if (lat == null || lng == null) return;
      map.setView([lat, lng], 14, { animate: true });
      L.circleMarker([lat, lng], {
        radius: 7,
        color: "#2563eb",
        fillColor: "#60a5fa",
        fillOpacity: 0.9,
        weight: 2,
      })
        .addTo(map)
        .bindPopup("You are here")
        .openPopup();
    }
    window.addEventListener("telepromos:locate", onLocate);
    return () => window.removeEventListener("telepromos:locate", onLocate);
  }, [map]);
  return null;
}
