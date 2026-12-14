import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useBookmarks } from "../context/BookmarksContext";
import DealCard from "../components/DealCard";
import CenteredMessage from "../components/CenteredMessage";
import { DEAL_CATEGORIES, categoryMeta, dealStatus } from "../utils/deal";

const FILTERS = [
  { key: "active", label: "Active" },
  { key: "upcoming", label: "Upcoming" },
  { key: "expired", label: "Expired" },
];

export default function BookmarksPage() {
  const { bookmarks, loading, error, refresh } = useBookmarks();
  const [filter, setFilter] = useState("active");

  const visible = useMemo(
    () => bookmarks.filter((deal) => dealStatus(deal) === filter),
    [bookmarks, filter],
  );

  const sections = useMemo(
    () =>
      DEAL_CATEGORIES.map((category) => ({
        ...category,
        deals: visible.filter((deal) => categoryMeta(deal).key === category.key),
      })).filter((section) => section.deals.length > 0),
    [visible],
  );

  return (
    <div className="deals-page px-4 pt-4 pb-6">
      <header className="mb-4 flex items-end justify-between gap-3">
        <div>
          <p className="text-[10px] font-extrabold uppercase tracking-[0.2em] text-primary">
            TelePromos
          </p>
          <h1 className="text-2xl font-black leading-tight tracking-tight text-content">
            Bookmarks
          </h1>
        </div>
        {!loading ? (
          <span className="active-count-pill">{bookmarks.length} saved</span>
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

      {loading ? <CenteredMessage text="Loading bookmarks..." /> : null}

      {!loading && error ? (
        <CenteredMessage text="Could not load bookmarks.">
          <button
            className="text-xs text-primary font-medium"
            onClick={refresh}
          >
            Retry
          </button>
        </CenteredMessage>
      ) : null}

      {!loading && !error && bookmarks.length === 0 ? (
        <CenteredMessage text="No bookmarks yet.">
          <p className="max-w-xs text-xs text-content-muted">
            Open a deal and tap the bookmark icon to save it here.
          </p>
          <Link
            to="/deals"
            className="mt-3 inline-flex rounded-md bg-primary px-3 py-2 text-xs font-semibold text-primary-on"
          >
            Browse deals
          </Link>
        </CenteredMessage>
      ) : null}

      {!loading && !error && bookmarks.length > 0 && visible.length === 0 ? (
        <CenteredMessage text="No bookmarks match this filter." />
      ) : null}

      {!loading && !error && visible.length > 0 ? (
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
      ) : null}
    </div>
  );
}
