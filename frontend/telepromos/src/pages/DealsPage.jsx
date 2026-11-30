import { useMemo, useState } from "react";
import { useDeals } from "../context/DealsContext";
import DealCard from "../components/DealCard";
import CenteredMessage from "../components/CenteredMessage";
import { DEAL_CATEGORIES, categoryMeta, dealStatus, sortDeals } from "../utils/deal";

const FILTERS = [
  { key: "active", label: "Active" },
  { key: "upcoming", label: "Upcoming" },
  { key: "expired", label: "Expired" },
  { key: "all", label: "All" },
];

const SORTS = {
  active: [{ key: "ending", label: "Ending soon" }],
  upcoming: [
    { key: "starting", label: "Starting soon" },
    { key: "latest", label: "Latest" },
  ],
  expired: [
    { key: "recent", label: "Recently expired" },
    { key: "latest", label: "Latest" },
  ],
  all: [
    { key: "ending", label: "Ending soon" },
    { key: "latest", label: "Latest" },
  ],
};

export default function DealsPage() {
  const { deals, loading, error, refresh } = useDeals();
  const [filter, setFilter] = useState("active");
  const [ordering, setOrdering] = useState("ending");

  const sorts = SORTS[filter];
  const effectiveOrdering = sorts.some((s) => s.key === ordering) ? ordering : sorts[0].key;

  const visible = useMemo(() => {
    const filtered = deals.filter(
      (deal) => filter === "all" || dealStatus(deal) === filter,
    );
    return sortDeals(filtered, effectiveOrdering);
  }, [deals, filter, effectiveOrdering]);

  const sections = useMemo(
    () =>
      DEAL_CATEGORIES.map((category) => ({
        ...category,
        deals: visible.filter((deal) => categoryMeta(deal).key === category.key),
      })).filter((section) => section.deals.length > 0),
    [visible],
  );

  const activeCount = useMemo(
    () => deals.filter((deal) => dealStatus(deal) === "active").length,
    [deals],
  );

  return (
    <div className="deals-page px-4 pt-4 pb-6">
      <header className="mb-4 flex items-end justify-between gap-3">
        <div>
          <p className="text-[10px] font-extrabold uppercase tracking-[0.2em] text-primary">
            TelePromos
          </p>
          <h1 className="text-2xl font-black leading-tight tracking-tight text-content">
            Deals
          </h1>
        </div>
        {!loading ? (
          <span className="active-count-pill">{activeCount} active</span>
        ) : null}
      </header>

      <div className="segmented segmented-compact mb-3">
        {FILTERS.map((f) => (
          <button
            key={f.key}
            className={filter === f.key ? "active" : ""}
            onClick={() => setFilter(f.key)}
          >
            {f.label}
          </button>
        ))}
      </div>

      <div className="flex items-center justify-end mb-3">
        {sorts.length === 1 ? (
          <span className="text-[11px] text-content-muted">
            Sorted by {sorts[0].label.toLowerCase()}
          </span>
        ) : (
          <div className="inline-flex rounded-lg bg-surface-tertiary p-0.5">
            {sorts.map((s) => (
              <button
                key={s.key}
                className={`sort-button ${
                  effectiveOrdering === s.key ? "active" : ""
                }`}
                onClick={() => setOrdering(s.key)}
              >
                {s.label}
              </button>
            ))}
          </div>
        )}
      </div>

      {loading ? <CenteredMessage text="Loading deals..." /> : null}

      {!loading && error ? (
        <CenteredMessage text="Could not load deals.">
          <button
            className="text-xs text-primary font-medium"
            onClick={refresh}
          >
            Retry
          </button>
        </CenteredMessage>
      ) : null}

      {!loading && !error && visible.length === 0 ? (
        <CenteredMessage text="No deals match this filter." />
      ) : null}

      {!loading && !error && visible.length > 0 ? (
        filter === "active" ? (
          <div className="mt-4 flex flex-col gap-5">
            {sections.map((section) => (
              <section key={section.key}>
                <h2
                  className="section-title"
                  style={{ "--section-accent": `var(${section.color})` }}
                >
                  <span className="section-dot" />
                  <span>{section.label}</span>
                  <span className="section-count">{section.deals.length}</span>
                </h2>
                <div className="flex flex-col gap-2">
                  {section.deals.map((deal) => (
                    <DealCard key={deal.id} deal={deal} />
                  ))}
                </div>
              </section>
            ))}
          </div>
        ) : (
          <div className="mt-3 flex flex-col gap-2">
            {visible.map((deal) => (
              <DealCard key={deal.id} deal={deal} />
            ))}
          </div>
        )
      ) : null}
    </div>
  );
}