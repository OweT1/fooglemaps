import { dealStatus, discountBadge } from "../utils/deal";

export default function DealBadge({ deal, compact }) {
  const expired = dealStatus(deal) === "expired";
  const label = discountBadge(deal);
  const className = compact ? "min-w-[44px] h-11" : "min-w-[56px] h-14";
  return (
    <div
      className={`discount-badge ${className}`}
      style={{ background: expired ? "var(--color-text-muted)" : "var(--color-primary)" }}
    >
      {label ?? "DEAL"}
    </div>
  );
}