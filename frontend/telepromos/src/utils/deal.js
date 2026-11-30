export function isDealActive(deal) {
  const now = Date.now();
  const from = deal.valid_from ? new Date(deal.valid_from).getTime() : 0;
  const until = deal.valid_until ? new Date(deal.valid_until).getTime() : Infinity;
  return from <= now && now <= until;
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

export function dealDuration(deal) {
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

export function sortDeals(deals, ordering) {
  const list = [...deals];
  if (ordering === "ending") {
    list.sort((a, b) => {
      const aUntil = a.valid_until ? new Date(a.valid_until).getTime() : Infinity;
      const bUntil = b.valid_until ? new Date(b.valid_until).getTime() : Infinity;
      return aUntil - bUntil || new Date(b.created_at || 0) - new Date(a.created_at || 0);
    });
  } else {
    list.sort((a, b) => new Date(b.created_at || 0) - new Date(a.created_at || 0));
  }
  return list;
}