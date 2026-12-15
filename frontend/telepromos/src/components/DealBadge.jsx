import { categoryMeta, dealStatus } from "../utils/deal";

export default function DealBadge({ deal, compact }) {
  const expired = dealStatus(deal) === "expired";
  const category = categoryMeta(deal);
  const className = compact ? "min-w-[46px] h-12 text-xl" : "min-w-[60px] h-16 text-2xl";
  const accent = `var(${category.color})`;
  return (
    <div
      className={`discount-badge ${className}`}
      style={{ background: expired ? "var(--color-text-muted)" : accent }}
      aria-label={category.label}
      title={deal.venue_name}
    >
      <span aria-hidden="true">{category.icon}</span>
    </div>
  );
}