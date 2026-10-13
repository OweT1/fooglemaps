import { useMemo, useState } from "react";
import { useDeals } from "../context/DealsContext";
import DealCard from "../components/DealCard";
import CenteredMessage from "../components/CenteredMessage";
import { isDealActive, sortDeals } from "../utils/deal";

const FILTERS = [
  { key: "active", label: "Active" },
  { key: "expired", label: "Expired" },
  { key: "all", label: "All" },
];

const SORTS = [
  { key: "ending", label: "Ending soon" },
  { key: "latest", label: "Latest" },
];

export default function DealsPage() {
  const { deals, loading, error, refresh } = useDeals();
  const [filter, setFilter] = useState("active");
  const [ordering, setOrdering] = useState("ending");

  const visible = useMemo(() => {
    const filtered = deals.filter((deal) => {
      if (filter === "all") return true;
      const active = isDealActive(deal);
      return filter === "active" ? active : !active;
    });
    return sortDeals(filtered, ordering);
  }, [deals, filter, ordering]);

  const activeCount = useMemo(() => deals.filter(isDealActive).length, [deals]);

  return (
    <div className="px-4 pt-4 pb-6">
      <header className="flex items-baseline justify-between mb-4">
        <h1 className="text-lg font-bold text-content">Deals</h1>
        {!loading ? <span className="text-xs text-content-muted">{activeCount} active</span> : null}
      </header>

      <div className="segmented mb-3">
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
        <div className="inline-flex rounded-lg bg-surface-tertiary p-0.5">
          {SORTS.map((s) => (
            <button
              key={s.key}
              className={`px-2.5 py-1 rounded-md text-[11px] font-medium ${
                ordering === s.key ? "bg-card text-content shadow-sm" : "text-content-secondary"
              }`}
              onClick={() => setOrdering(s.key)}
            >
              {s.label}
            </button>
          ))}
        </div>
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
        <div className="flex flex-col gap-2 mt-3">
          {visible.map((deal) => (
            <DealCard key={deal.id} deal={deal} />
          ))}
        </div>
      ) : null}
    </div>
  );
}