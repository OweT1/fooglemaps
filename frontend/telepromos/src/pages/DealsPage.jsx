import { useMemo, useState } from "react";
import { useDeals } from "../context/DealsContext";
import DealCard from "../components/DealCard";
import CenteredMessage from "../components/CenteredMessage";
import { dealStatus, sortDeals } from "../utils/deal";

const FILTERS = [
  { key: "active", label: "Active" },
  { key: "upcoming", label: "Upcoming" },
  { key: "expired", label: "Expired" },
  { key: "all", label: "All" },
];

const SECTIONS = [
  { key: "food", label: "Food" },
  { key: "skincare", label: "Skincare" },
  { key: "new_openings", label: "New Openings" },
  { key: "others", label: "Others" },
];

function categoryOf(deal) {
  const category = deal.category || "others";
  return SECTIONS.some((section) => section.key === category) ? category : "others";
}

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

  const activeCount = useMemo(
    () => deals.filter((deal) => dealStatus(deal) === "active").length,
    [deals],
  );

  return (
    <div className="px-4 pt-4 pb-6">
      <header className="flex items-baseline justify-between mb-4">
        <h1 className="text-lg font-bold text-content">Deals</h1>
        {!loading ? <span className="text-xs text-content-muted">{activeCount} active</span> : null}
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
                className={`px-2.5 py-1 rounded-md text-[11px] font-medium ${
                  effectiveOrdering === s.key
                    ? "bg-card text-content shadow-sm"
                    : "text-content-secondary"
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
          <div className="mt-3 flex flex-col gap-4">
            {SECTIONS.map((section) => {
              const sectionDeals = visible.filter(
                (deal) => categoryOf(deal) === section.key,
              );
              if (sectionDeals.length === 0) return null;
              return (
                <section key={section.key}>
                  <h2 className="mb-2 text-xs font-semibold uppercase tracking-wide text-content-muted">
                    {section.label}
                  </h2>
                  <div className="flex flex-col gap-2">
                    {sectionDeals.map((deal) => (
                      <DealCard key={deal.id} deal={deal} />
                    ))}
                  </div>
                </section>
              );
            })}
          </div>
        ) : (
          <div className="flex flex-col gap-2 mt-3">
            {visible.map((deal) => (
              <DealCard key={deal.id} deal={deal} />
            ))}
          </div>
        )
      ) : null}
    </div>
  );
}