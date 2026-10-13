import { Link } from "react-router-dom";
import DealBadge from "./DealBadge";
import { isDealActive, endsIn } from "../utils/deal";

export default function DealCard({ deal }) {
  const active = isDealActive(deal);
  const ending = endsIn(deal);

  return (
    <Link to={`/deal/${deal.id}`} className="deal-card">
      <DealBadge deal={deal} />
      <div className="flex-1 min-w-0">
        <h3 className="truncate text-sm font-semibold text-content">{deal.title}</h3>
        <p className="truncate text-xs text-content-secondary">{deal.venue_name}</p>
        {deal.address ? (
          <p className="truncate text-xs text-content-muted">{deal.address}</p>
        ) : null}
      </div>
      <div className="flex flex-col items-end gap-1 shrink-0">
        <span
          className="text-[11px] font-medium px-2 py-0.5 rounded-md"
          style={{
            color: active ? "var(--color-success)" : "var(--color-text-muted)",
            background: active ? "color-mix(in srgb, var(--color-success) 12%, transparent)" : "transparent",
          }}
        >
          {active ? ending ?? "ongoing" : "expired"}
        </span>
      </div>
    </Link>
  );
}