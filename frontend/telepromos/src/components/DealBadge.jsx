import { categoryMeta, dealStatus, discountBadge } from "../utils/deal";

export default function DealBadge({ deal, compact }) {
  const expired = dealStatus(deal) === "expired";
  const label = discountBadge(deal);
  const className = compact ? "min-w-[46px] h-12" : "min-w-[60px] h-16";
  const accent = `var(${categoryMeta(deal).color})`;
  return (
    <div
      className={`discount-badge ${className}`}
      style={{ background: expired ? "var(--color-text-muted)" : accent }}
    >
      {label ?? "DEAL"}
    </div>
  );
}