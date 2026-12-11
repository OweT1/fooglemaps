import { useEffect, useState } from "react";
import { apiFetch, isDevMode } from "../api";
import AdminTabs from "../components/AdminTabs";
import CenteredMessage from "../components/CenteredMessage";

const STATUS_STYLES = {
  success: "bg-surface text-success",
  partial: "bg-surface text-content-secondary",
  failed: "bg-surface text-danger",
  running: "bg-surface text-content-muted",
};

function formatDateTime(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString("en-SG", { dateStyle: "medium", timeStyle: "short" });
}

function formatDuration(start, finish) {
  if (!start || !finish) return "—";
  const startDate = new Date(start);
  const finishDate = new Date(finish);
  if (Number.isNaN(startDate.getTime()) || Number.isNaN(finishDate.getTime())) {
    return "—";
  }
  const seconds = Math.max(0, Math.round((finishDate - startDate) / 1000));
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  const remaining = seconds % 60;
  return `${minutes}m ${remaining}s`;
}

function formatMediaSource(value) {
  if (value === "telegram") return "Telegram";
  if (value === "instagram") return "Instagram";
  return value || "Unknown";
}

function fixtureSources() {
  return [
    { id: "fixture-1", username: "sgfooddeals", media_source: "instagram", is_active: true },
    { id: "fixture-2", username: "promoalerts", media_source: "telegram", is_active: true },
  ];
}

function fixtureRuns() {
  const now = Date.now();
  return [
    {
      id: "fixture-run-1",
      trigger: "scheduled",
      status: "partial",
      started_at: new Date(now - 1000 * 60 * 30).toISOString(),
      finished_at: new Date(now - 1000 * 60 * 30 + 42000).toISOString(),
      posts_limit: 10,
      sources_total: 2,
      sources_failed: 1,
      new_deals: 3,
      error: null,
      results: [
        {
          source_id: "fixture-1",
          username: "sgfooddeals",
          media_source: "instagram",
          new_deals: 3,
          error: null,
        },
        {
          source_id: "fixture-2",
          username: "promoalerts",
          media_source: "instagram",
          new_deals: 0,
          error: "Instagram session cookie expired",
        },
      ],
    },
    {
      id: "fixture-run-2",
      trigger: "manual",
      status: "success",
      started_at: new Date(now - 1000 * 60 * 60 * 6).toISOString(),
      finished_at: new Date(now - 1000 * 60 * 60 * 6 + 18000).toISOString(),
      posts_limit: 10,
      sources_total: 1,
      sources_failed: 0,
      new_deals: 2,
      error: null,
      results: [
        {
          source_id: "fixture-1",
          username: "sgfooddeals",
          media_source: "instagram",
          new_deals: 2,
          error: null,
        },
      ],
    },
  ];
}

function StatusBadge({ status }) {
  return (
    <span
      className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
        STATUS_STYLES[status] ?? STATUS_STYLES.running
      }`}
    >
      {status}
    </span>
  );
}

function RunRow({ run, expanded, onToggle }) {
  const hasDetails = Boolean(run.error) || Boolean(run.results?.length);
  return (
    <div className="rounded-lg border border-border bg-card">
      <button
        type="button"
        className="flex w-full items-start justify-between gap-3 p-3 text-left"
        onClick={onToggle}
        disabled={!hasDetails}
      >
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={run.status} />
            <span className="text-[11px] font-medium capitalize text-content-secondary">
              {run.trigger}
            </span>
            <span className="text-[11px] text-content-muted">
              {formatDateTime(run.started_at)}
            </span>
          </div>
          <div className="mt-1.5 text-xs text-content-secondary">
            {run.new_deals} new deal{run.new_deals === 1 ? "" : "s"}
            <span className="text-content-muted"> · </span>
            {run.sources_total - run.sources_failed}/{run.sources_total} source
            {run.sources_total === 1 ? "" : "s"} ok
            <span className="text-content-muted"> · </span>
            {formatDuration(run.started_at, run.finished_at)}
          </div>
          {run.error ? (
            <p className="mt-1 line-clamp-2 text-xs text-danger">{run.error}</p>
          ) : null}
        </div>
        {hasDetails ? (
          <span className="shrink-0 text-[11px] text-content-muted">
            {expanded ? "Hide" : "Details"}
          </span>
        ) : null}
      </button>

      {expanded && hasDetails ? (
        <div className="border-t border-border px-3 py-2">
          {run.results?.length ? (
            <ul className="space-y-1.5">
              {run.results.map((result) => (
                <li key={result.source_id} className="text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-content-secondary">
                      {result.username}
                    </span>
                    <span className={result.error ? "text-danger" : "text-content-muted"}>
                      {result.error ? "Failed" : `${result.new_deals} new`}
                    </span>
                  </div>
                  {result.error ? (
                    <p className="mt-0.5 break-words text-[11px] text-danger">
                      {result.error}
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

export default function AdminIngestionPage() {
  const [sources, setSources] = useState([]);
  const [sourcesLoading, setSourcesLoading] = useState(true);
  const [ingestSourceId, setIngestSourceId] = useState("");
  const [postsLimit, setPostsLimit] = useState("10");
  const [notify, setNotify] = useState(true);
  const [ingesting, setIngesting] = useState(false);
  const [ingestError, setIngestError] = useState(null);
  const [ingestResult, setIngestResult] = useState(null);

  const [runs, setRuns] = useState([]);
  const [runsLoading, setRunsLoading] = useState(true);
  const [runsError, setRunsError] = useState(null);
  const [expandedRunId, setExpandedRunId] = useState(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setSourcesLoading(true);
      setIngestError(null);
      try {
        const data = isDevMode
          ? fixtureSources()
          : await apiFetch("/admin/deals/sources?limit=200");
        if (!cancelled) setSources(data);
      } catch (e) {
        if (!cancelled) setIngestError(e.message);
      } finally {
        if (!cancelled) setSourcesLoading(false);
      }
    }
    load();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setRunsLoading(true);
      setRunsError(null);
      try {
        const data = isDevMode
          ? fixtureRuns()
          : await apiFetch("/admin/ingestion/runs?limit=100");
        if (!cancelled) setRuns(data);
      } catch (e) {
        if (!cancelled) setRunsError(e.message);
      } finally {
        if (!cancelled) setRunsLoading(false);
      }
    }
    load();
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  async function submitIngest(event) {
    event.preventDefault();
    if (isDevMode) return;
    setIngesting(true);
    setIngestError(null);
    setIngestResult(null);
    try {
      const payload = {
        posts_limit: Math.max(1, Math.min(50, Number(postsLimit) || 10)),
        notify,
      };
      if (ingestSourceId) payload.source_id = ingestSourceId;
      const data = await apiFetch("/admin/ingestion/run", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      setIngestResult(data);
      setReloadKey((key) => key + 1);
    } catch (e) {
      setIngestError(e.message);
    } finally {
      setIngesting(false);
    }
  }

  function toggleRun(runId) {
    setExpandedRunId((current) => (current === runId ? null : runId));
  }

  return (
    <div className="px-4 pt-4 pb-8">
      <AdminTabs />

      <div className="flex items-start justify-between gap-3">
        <div>
          <h1 className="text-lg font-bold text-content">Data ingestion</h1>
          <p className="mt-0.5 text-xs text-content-muted">
            Ingest deals from configured sources and review past runs
          </p>
        </div>
      </div>

      <section className="mt-4 rounded-lg border border-border bg-card p-4">
        <h2 className="text-sm font-semibold text-content">Ingest deals</h2>
        <p className="mt-0.5 text-xs text-content-muted">
          Pull posts from a configured source and run deal extraction.
        </p>

        <form className="mt-3 space-y-3" onSubmit={submitIngest}>
          <label className="block">
            <span className="text-xs font-semibold text-content-secondary">Source</span>
            <select
              value={ingestSourceId}
              onChange={(event) => setIngestSourceId(event.target.value)}
              className="mt-1 w-full rounded-md border border-border bg-surface px-3 py-2 text-sm text-content"
              disabled={sourcesLoading || ingesting}
            >
              <option value="">All active Instagram sources</option>
              {sources.map((source) => (
                <option key={source.id} value={source.id}>
                  {source.username} ({formatMediaSource(source.media_source)}
                  {source.is_active ? "" : ", inactive"})
                </option>
              ))}
            </select>
          </label>

          <label className="block">
            <span className="text-xs font-semibold text-content-secondary">
              Posts to ingest
            </span>
            <input
              type="number"
              min="1"
              max="50"
              value={postsLimit}
              onChange={(event) => setPostsLimit(event.target.value)}
              className="mt-1 w-full rounded-md border border-border bg-surface px-3 py-2 text-sm text-content"
              disabled={ingesting}
            />
            <span className="mt-1 block text-[11px] text-content-muted">
              Max 50 posts per source. Existing post shortcodes are skipped.
            </span>
          </label>

          <label className="flex items-center gap-2 text-xs text-content-secondary">
            <input
              type="checkbox"
              checked={notify}
              onChange={(event) => setNotify(event.target.checked)}
              disabled={ingesting}
            />
            Send Telegram notifications for new deals
          </label>

          {isDevMode ? (
            <p className="text-[11px] text-content-muted">
              Dev mode: ingestion is disabled; this form shows the intended flow.
            </p>
          ) : null}

          {ingestError ? <p className="text-xs text-danger">{ingestError}</p> : null}

          {ingestResult ? (
            <div className="rounded-md bg-surface px-3 py-2 text-xs text-content-secondary">
              <div className="font-medium text-content">
                Ingested {ingestResult.total_new_deals} new deal
                {ingestResult.total_new_deals === 1 ? "" : "s"}
                {ingestResult.notified ? " and notified users" : ""}.
              </div>
              {ingestResult.sources?.length ? (
                <ul className="mt-1 space-y-0.5">
                  {ingestResult.sources.map((result) => (
                    <li key={result.source_id}>
                      {result.username}: {result.new_deals} new
                      {result.error ? ` (${result.error})` : ""}
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>
          ) : null}

          <div className="flex gap-2">
            <button
              type="submit"
              className="rounded-md bg-primary px-3 py-2 text-xs font-semibold text-primary-on disabled:opacity-60"
              disabled={ingesting || isDevMode}
            >
              {ingesting ? "Ingesting..." : "Run ingestion"}
            </button>
            <button
              type="button"
              className="rounded-md border border-border px-3 py-2 text-xs font-medium text-content-secondary"
              onClick={() => setReloadKey((key) => key + 1)}
              disabled={runsLoading || ingesting}
            >
              {runsLoading ? "Loading runs..." : "Refresh runs"}
            </button>
          </div>
        </form>
      </section>

      <section className="mt-4">
        <div className="flex items-center justify-between gap-3">
          <h2 className="text-sm font-semibold text-content">Ingestion runs</h2>
          <button
            type="button"
            className="text-xs font-medium text-primary"
            onClick={() => setReloadKey((key) => key + 1)}
            disabled={runsLoading}
          >
            Refresh
          </button>
        </div>

        {runsError ? (
          <CenteredMessage text={runsError}>
            <button
              className="text-xs font-medium text-primary"
              onClick={() => setReloadKey((key) => key + 1)}
            >
              Retry
            </button>
          </CenteredMessage>
        ) : runsLoading ? (
          <CenteredMessage text="Loading ingestion runs..." />
        ) : runs.length === 0 ? (
          <CenteredMessage text="No ingestion runs yet" />
        ) : (
          <div className="mt-2 flex flex-col gap-2">
            {runs.map((run) => (
              <RunRow
                key={run.id}
                run={run}
                expanded={expandedRunId === run.id}
                onToggle={() => toggleRun(run.id)}
              />
            ))}
          </div>
        )}
      </section>

      {isDevMode ? (
        <p className="mt-4 text-center text-[11px] text-content-muted">
          Dev mode: fixture runs only
        </p>
      ) : null}
    </div>
  );
}
