import geoConfig from "@shared-geo";

export const LOCATIONS_PREVIEW_LIMIT = 5;

export const DEAL_CATEGORIES = [
  { key: "food", label: "Food", color: "--color-category-food", icon: "🍜" },
  { key: "skincare", label: "Skincare", color: "--color-category-skincare", icon: "✨" },
  {
    key: "new_openings",
    label: "New Openings",
    color: "--color-category-new-openings",
    icon: "🆕",
  },
  { key: "others", label: "Others", color: "--color-category-others", icon: "🏷️" },
];

export function categoryMeta(dealOrKey) {
  const key =
    typeof dealOrKey === "string" ? dealOrKey : dealOrKey?.category || "others";
  return (
    DEAL_CATEGORIES.find((category) => category.key === key) ??
    DEAL_CATEGORIES[DEAL_CATEGORIES.length - 1]
  );
}

export function dealStatus(deal) {
  const now = Date.now();
  const from = deal.valid_from ? new Date(deal.valid_from).getTime() : 0;
  const until = deal.valid_until ? new Date(deal.valid_until).getTime() : Infinity;
  if (until < now) return "expired";
  if (from > now) return "upcoming";
  return "active";
}

export function isDealActive(deal) {
  return dealStatus(deal) === "active";
}

export function isInSingapore(lat, lng) {
  if (lat == null || lng == null) return false;
  const { min_lat: minLat, max_lat: maxLat, min_lng: minLng, max_lng: maxLng } = geoConfig.singapore_bounds;
  return lat >= minLat && lat <= maxLat && lng >= minLng && lng <= maxLng;
}

export function isSuspiciousCentroid(lat, lng) {
  if (lat == null || lng == null) return false;
  const { lat: centerLat, lng: centerLng } = geoConfig.suspicious_centroid;
  return Number(lat) === centerLat && Number(lng) === centerLng;
}

export function mentionsMalaysia(deal) {
  return [deal?.address, deal?.location_address].some((value) =>
    String(value || "").toLowerCase().includes("malaysia"),
  );
}

export function startsIn(deal) {
  if (!deal.valid_from) return null;
  const diff = new Date(deal.valid_from).getTime() - Date.now();
  if (diff <= 0) return null;
  const days = Math.max(1, Math.ceil(diff / 86_400_000));
  return `upcoming in ${days} day${days === 1 ? "" : "s"}`;
}

export function endsIn(deal) {
  if (!deal.valid_until) return null; // ongoing
  const diff = new Date(deal.valid_until).getTime() - Date.now();
  if (diff <= 0) return "expired";
  const hours = diff / 3_600_000;
  const days = diff / 86_400_000;
  if (days >= 1) return days < 2 ? "ends tomorrow" : `ends in ${Math.ceil(days)}d`;
  if (hours >= 1) return `ends in ${Math.ceil(hours)}h`;
  return "ends soon";
}

export function timeLabel(deal) {
  const status = dealStatus(deal);
  if (status === "active") return endsIn(deal) ?? "Ongoing";
  if (status === "upcoming") return startsIn(deal) ?? "Upcoming";
  return "Expired";
}

export function dealDuration(deal) {
  if (dealStatus(deal) === "upcoming") return `From ${formatDate(deal.valid_from)}`;
  if (!deal.valid_until) return "Ongoing";
  return `Until ${formatDate(deal.valid_until)}`;
}

export function formatDate(iso) {
  return new Date(iso).toLocaleDateString("en-SG", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

export function discountBadge(deal) {
  if (deal.pct_off != null) return `-${deal.pct_off}%`;
  if (deal.discount_text) return deal.discount_text.slice(0, 28);
  return null;
}

export function parseDeals(collection) {
  return (collection?.features ?? [])
    .map((feature) => {
      const lat = feature.geometry?.coordinates?.[1] ?? null;
      const lng = feature.geometry?.coordinates?.[0] ?? null;
      const suspicious = isSuspiciousCentroid(lat, lng);
      return {
        ...feature.properties,
        lat: suspicious ? null : lat,
        lng: suspicious ? null : lng,
      };
    })
    .filter((deal) => deal.id);
}

export function dedupeDealsById(deals) {
  const seen = new Set();
  const out = [];
  for (const deal of deals) {
    const key = String(deal.id);
    if (seen.has(key)) continue;
    seen.add(key);
    const locationCount = deal.location_count ?? 1;
    out.push({
      ...deal,
      address: locationCount > 1 ? "Multiple Locations" : deal.address,
      location_count: locationCount,
    });
  }
  return out;
}

function time(value, fallback) {
  return value ? new Date(value).getTime() : fallback;
}

export function sortDeals(deals, ordering) {
  const list = [...deals];
  const latest = (a, b) => time(b.created_at, 0) - time(a.created_at, 0);
  if (ordering === "started") {
    list.sort((a, b) => time(b.valid_from, 0) - time(a.valid_from, 0) || latest(a, b));
  } else if (ordering === "starting") {
    list.sort((a, b) => time(a.valid_from, Infinity) - time(b.valid_from, Infinity) || latest(a, b));
  } else if (ordering === "recent") {
    list.sort((a, b) => time(b.valid_until, 0) - time(a.valid_until, 0) || latest(a, b));
  } else if (ordering === "ending") {
    list.sort((a, b) => time(a.valid_until, Infinity) - time(b.valid_until, Infinity) || latest(a, b));
  } else {
    list.sort(latest);
  }
  return list;
}