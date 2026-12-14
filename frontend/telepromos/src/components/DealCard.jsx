import { Link } from "react-router-dom";
import BookmarkButton from "./BookmarkButton";
import DealBadge from "./DealBadge";
import { categoryMeta, dealStatus, endsIn, startsIn } from "../utils/deal";

export default function DealCard({ deal }) {
  const status = dealStatus(deal);
  const label =
    status === "active"
      ? endsIn(deal) ?? "ongoing"
      : status === "upcoming"
        ? startsIn(deal)
        : "expired";
  const tint = status === "active" ? "--color-success" : "--color-primary";
  const category = categoryMeta(deal);
  const accent = `var(${category.color})`;
  const showDiscount =
    deal.discount_text && (status === "upcoming" || deal.pct_off == null);

  return (
    <Link
      to={`/deal/${deal.id}`}
      className="deal-card"
      style={{ "--card-accent": accent }}
    >
      <DealBadge deal={deal} />
      <div className="flex-1 min-w-0">
        <h3 className="truncate text-sm font-extrabold leading-tight text-content">
          {deal.title}
        </h3>
        <p className="mt-0.5 truncate text-xs font-semibold text-content-secondary">
          {deal.venue_name}
        </p>
        <div className="mt-1.5 flex items-center gap-1.5">
          <span
            className="category-chip"
            style={{
              color: accent,
              background: `color-mix(in srgb, ${accent} 16%, transparent)`,
            }}
          >
            {category.label}
          </span>
          {showDiscount ? (
            <span className="truncate text-[11px] font-bold" style={{ color: accent }}>
              {deal.discount_text}
            </span>
          ) : null}
        </div>
        {deal.address ? (
          <p className="mt-1 truncate text-[11px] text-content-muted">{deal.address}</p>
        ) : null}
      </div>
      <div className="flex shrink-0 flex-col items-end gap-1.5">
        <BookmarkButton deal={deal} stopPropagation />
        <span
          className="status-pill"
          style={{
            color: status === "expired" ? "var(--color-text-muted)" : `var(${tint})`,
            background:
              status === "expired"
                ? "transparent"
                : `color-mix(in srgb, var(${tint}) 14%, transparent)`,
          }}
        >
          {label}
        </span>
      </div>
    </Link>
  );
}