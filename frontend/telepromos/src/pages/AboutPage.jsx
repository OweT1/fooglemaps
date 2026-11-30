import { useEffect, useState } from "react";
import { apiFetch, isDevMode } from "../api";
import { DEAL_SOURCE_FIXTURES } from "../data/deals";
import CenteredMessage from "../components/CenteredMessage";

function sourceUrl(source) {
  const username = source.username.replace(/^@/, "");
  return source.media_source === "telegram"
    ? `https://t.me/${username}`
    : `https://www.instagram.com/${username}/`;
}

export default function AboutPage() {
  const [sources, setSources] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const data = isDevMode
          ? DEAL_SOURCE_FIXTURES
          : await apiFetch("/deals/sources");
        if (!cancelled) setSources(data);
      } catch (e) {
        if (!cancelled) setError(e.message);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    load();
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="deals-page px-4 pt-4 pb-6">
      <header className="mb-4">
        <p className="text-[10px] font-extrabold uppercase tracking-[0.2em] text-primary">
          TelePromos
        </p>
        <h1 className="text-2xl font-black leading-tight tracking-tight text-content">
          About
        </h1>
      </header>

      <section className="about-intro-card">
        <h2 className="text-sm font-extrabold text-content">
          Deals, without the scrolling
        </h2>
        <p className="mt-1.5 text-xs leading-relaxed text-content-secondary">
          TelePromos collects publicly shared promotions from the creators and
          channels below, then organises them so you can find something good
          quickly.
        </p>
      </section>

      <section className="mt-5">
        <h2
          className="section-title"
          style={{ "--section-accent": "var(--color-primary)" }}
        >
          <span className="section-dot" />
          <span>Sources</span>
          <span className="section-count">{sources.length}</span>
        </h2>
        <p className="mb-2 text-[11px] text-content-muted">
          Deal information is credited to these accounts.
        </p>

        {loading ? <CenteredMessage text="Loading sources..." /> : null}

        {!loading && error ? (
          <CenteredMessage text="Could not load sources.">
            <button
              className="text-xs text-primary font-medium"
              onClick={() => window.location.reload()}
            >
              Retry
            </button>
          </CenteredMessage>
        ) : null}

        {!loading && !error && sources.length === 0 ? (
          <CenteredMessage text="No sources available yet." />
        ) : null}

        {!loading && !error && sources.length > 0 ? (
          <div className="flex flex-col gap-2">
            {sources.map((source) => {
              const media =
                source.media_source === "telegram" ? "telegram" : "instagram";
              return (
                <a
                  key={`${media}-${source.username}`}
                  className="source-card"
                  href={sourceUrl(source)}
                  target="_blank"
                  rel="noreferrer"
                >
                  <span
                    className="source-badge"
                    style={{
                      color: "var(--color-on-primary)",
                      background:
                        media === "telegram"
                          ? "var(--color-telegram)"
                          : "var(--color-instagram)",
                    }}
                  >
                    {media === "telegram" ? "TG" : "IG"}
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-bold text-content">
                      @{source.username}
                    </p>
                    <p className="text-[11px] capitalize text-content-muted">
                      {media}
                    </p>
                  </div>
                  <span className="text-content-muted">↗</span>
                </a>
              );
            })}
          </div>
        ) : null}
      </section>

      <p className="mt-6 text-center text-[11px] text-content-muted">
        All content belongs to its respective creators.
      </p>
      {isDevMode ? (
        <p className="mt-2 text-center text-[11px] text-content-muted">
          Dev mode: showing fixture sources
        </p>
      ) : null}
    </div>
  );
}
