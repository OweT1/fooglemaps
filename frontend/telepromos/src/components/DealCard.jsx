import { Link } from "react-router-dom";
import DealBadge from "./DealBadge";
import { dealStatus, endsIn, startsIn } from "../utils/deal";

export default function DealCard({ deal }) {
  const status = dealStatus(deal);
  const label =
    status === "active"
      ? endsIn(deal) ?? "ongoing"
      : status === "upcoming"
        ? startsIn(deal)
        : "expired";
  const tint = status === "active" ? "--color-success" : "--color-primary";

  return (
    <Link to={`/deal/${deal.id}`} className="deal-card">
      <DealBadge deal={deal} />
      <div className="flex-1 min-w-0">
        <h3 className="truncate text-sm font-semibold text-content">{deal.title}</h3>
        <p className="truncate text-xs text-content-secondary">{deal.venue_name}</p>
        {status === "upcoming" && deal.discount_text ? (
          <p className="truncate text-xs text-content-secondary">{deal.discount_text}</p>
        ) : null}
        {deal.address ? (
          <p className="truncate text-xs text-content-muted">{deal.address}</p>
        ) : null}
      </div>
      <div className="flex flex-col items-end gap-1 shrink-0">
        <span
          className="text-[11px] font-medium px-2 py-0.5 rounded-md"
          style={{
            color: status === "expired" ? "var(--color-text-muted)" : `var(${tint})`,
            background:
              status === "expired"
                ? "transparent"
                : `color-mix(in srgb, var(${tint}) 12%, transparent)`,
          }}
        >
          {label}
        </span>
      </div>
    </Link>
  );
}