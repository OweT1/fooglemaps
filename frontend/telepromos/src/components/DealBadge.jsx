import { discountBadge, isDealActive } from "../utils/deal";

export default function DealBadge({ deal, compact }) {
  const active = isDealActive(deal);
  const label = discountBadge(deal);
  const className = compact ? "min-w-[44px] h-11" : "min-w-[56px] h-14";
  return (
    <div
      className={`discount-badge ${className}`}
      style={{ background: active ? "var(--color-primary)" : "var(--color-text-muted)" }}
    >
      {label ?? "DEAL"}
    </div>
  );
}