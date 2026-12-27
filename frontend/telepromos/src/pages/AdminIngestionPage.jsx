import { useEffect, useState } from "react";
import { apiFetch, isDevMode } from "../api";
import AdminTabs from "../components/AdminTabs";
import CenteredMessage from "../components/CenteredMessage";

const ACTION_LABELS = {
  source_ingest: "Source ingest",
  rescrape: "Re-scrape IG",
  reextract: "Re-extract",
  reingest: "Re-ingest IG",
};

const STATUS_STYLES = {
  pending: "bg-surface text-content-muted",
  running: "bg-surface text-primary",
  successful: "bg-surface text-success",
  partial: "bg-surface text-content-secondary",
  failed: "bg-surface text-danger",
  stuck: "bg-surface text-danger",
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
      id: "fixture-run-pending",
      trigger: "manual",
      status: "pending",
      created_at: new Date(now - 1000 * 10).toISOString(),
      started_at: null,
      finished_at: null,
      posts_limit: 10,
      attempts: 0,
      notify: true,
      sources_total: 0,
      sources_failed: 0,
      new_deals: 0,
      error: null,
      results: [],
    },
    {
      id: "fixture-run-1",
      trigger: "scheduled",
      status: "partial",
      created_at: new Date(now - 1000 * 60 * 30).toISOString(),
      started_at: new Date(now - 1000 * 60 * 30).toISOString(),
      finished_at: new Date(now - 1000 * 60 * 30 + 42000).toISOString(),
      posts_limit: 10,
      attempts: 1,
      notify: true,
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
      status: "successful",
      created_at: new Date(now - 1000 * 60 * 60 * 6).toISOString(),
      started_at: new Date(now - 1000 * 60 * 60 * 6).toISOString(),
      finished_at: new Date(now - 1000 * 60 * 60 * 6 + 18000).toISOString(),
      posts_limit: 10,
      attempts: 1,
      notify: true,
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
    {
      id: "fixture-run-3",
      trigger: "scheduled",
      status: "stuck",
      created_at: new Date(now - 1000 * 60 * 60 * 3).toISOString(),
      started_at: new Date(now - 1000 * 60 * 60 * 3).toISOString(),
      finished_at: new Date(now - 1000 * 60 * 55).toISOString(),
      posts_limit: 10,
      attempts: 2,
      notify: true,
      sources_total: 0,
      sources_failed: 0,
      new_deals: 0,
      error: "Run exceeded 300s without finishing; marked stuck",
      results: [],
    },
  ];
}

function StatusBadge({ status }) {
  return (
    <span
      className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
        STATUS_STYLES[status] ?? STATUS_STYLES.pending
      }`}
    >
      {status}
    </span>
  );
}

function RunRow({ run, expanded, onToggle, onRetry, retrying }) {
  const action = run.action || "source_ingest";
  const isPostAction = action !== "source_ingest";
  const firstDetails = run.results?.[0]?.details;
  const shortcode = firstDetails?.shortcode || run.results?.[0]?.username;
  const hasDetails =
    Boolean(run.error) ||
    Boolean(run.results?.length) ||
    Boolean(firstDetails?.caption);
  const canRetry =
    run.status === "partial" || run.status === "failed" || run.status === "stuck";
  return (
    <div className="rounded-lg border border-border bg-card">
      <div className="flex w-full items-start justify-between gap-3 p-3">
        <button
          type="button"
          className="min-w-0 flex-1 text-left"
          onClick={onToggle}
          disabled={!hasDetails}
        >
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={run.status} />
            <span className="text-[11px] font-medium text-content-secondary">
              {ACTION_LABELS[action] || action}
            </span>
            <span className="text-[11px] text-content-muted">
              {formatDateTime(run.created_at || run.started_at)}
            </span>
          </div>
          <div className="mt-1.5 text-xs text-content-secondary">
            {isPostAction ? (
              <>
                {shortcode || (run.deal_post_id ? run.deal_post_id.slice(0, 8) : "Post action")}
                <span className="text-content-muted"> · </span>
                {run.new_deals} new deal{run.new_deals === 1 ? "" : "s"}
              </>
            ) : (
              <>
                {run.new_deals} new deal{run.new_deals === 1 ? "" : "s"}
                <span className="text-content-muted"> · </span>
                {run.sources_total - run.sources_failed}/{run.sources_total} source
                {run.sources_total === 1 ? "" : "s"} ok
              </>
            )}
            <span className="text-content-muted"> · </span>
            {formatDuration(run.started_at, run.finished_at)}
          </div>
          {run.error ? (
            <p className="mt-1 line-clamp-2 text-xs text-danger">{run.error}</p>
          ) : null}
        </button>
        <div className="flex shrink-0 flex-col items-end gap-1">
          {hasDetails ? (
            <span className="text-[11px] text-content-muted">
              {expanded ? "Hide" : "Details"}
            </span>
          ) : null}
          {canRetry ? (
            <button
              type="button"
              className="rounded-md border border-border px-2 py-1 text-[11px] font-medium text-primary disabled:opacity-60"
              onClick={() => onRetry(run.id)}
              disabled={retrying}
            >
              {retrying ? "Queuing..." : "Retry"}
            </button>
          ) : null}
        </div>
      </div>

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
                  {result.details?.caption ? (
                    <p className="mt-0.5 whitespace-pre-wrap break-words text-[11px] text-content-muted">
                      {result.details.caption}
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
  const [queuedRun, setQueuedRun] = useState(null);

  const [runs, setRuns] = useState([]);
  const [runsLoading, setRunsLoading] = useState(true);
  const [runsError, setRunsError] = useState(null);
  const [retryError, setRetryError] = useState(null);
  const [retryingRunId, setRetryingRunId] = useState(null);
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

  // Keep polling while a run is queued or in progress so the page reflects the
  // scheduler picking it up without a manual refresh.
  useEffect(() => {
    if (isDevMode) return undefined;
    const active = runs.some(
      (run) => run.status === "pending" || run.status === "running"
    );
    if (!active) return undefined;
    const id = setInterval(() => setReloadKey((key) => key + 1), 15000);
    return () => clearInterval(id);
  }, [runs]);

  async function submitIngest(event) {
    event.preventDefault();
    if (isDevMode) return;
    setIngesting(true);
    setIngestError(null);
    setQueuedRun(null);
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
      setQueuedRun(data);
      setReloadKey((key) => key + 1);
    } catch (e) {
      setIngestError(e.message);
    } finally {
      setIngesting(false);
    }
  }

  async function retryRun(runId) {
    if (isDevMode) return;
    setRetryingRunId(runId);
    setRetryError(null);
    try {
      await apiFetch(`/admin/ingestion/runs/${runId}/retry`, { method: "POST" });
      setReloadKey((key) => key + 1);
    } catch (e) {
      setRetryError(e.message);
    } finally {
      setRetryingRunId(null);
    }
  }

  function toggleRun(runId) {
    setExpandedRunId((current) => (current === runId ? null : runId));
  }

  const runningCount = runs.filter((run) => run.status === "running").length;
  const pendingCount = runs.filter((run) => run.status === "pending").length;

  return (
    <div className="px-4 pt-4 pb-8">
      <AdminTabs />

      <div className="flex items-start justify-between gap-3">
        <div>
          <h1 className="text-lg font-bold text-content">Data ingestion</h1>
          <p className="mt-0.5 text-xs text-content-muted">
            Queue ingestion jobs and review past runs
          </p>
        </div>
      </div>

      <section className="mt-4 rounded-lg border border-border bg-card p-4">
        <h2 className="text-sm font-semibold text-content">Queue ingestion</h2>
        <p className="mt-0.5 text-xs text-content-muted">
          Jobs are processed by the scheduler one at a time, so they keep running
          even if you leave this page.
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

          {queuedRun ? (
            <div className="rounded-md bg-surface px-3 py-2 text-xs text-content-secondary">
              <span className="font-medium text-content">Run queued.</span> The
              scheduler will process it within ~30s as a single job.
            </div>
          ) : null}

          <div className="flex gap-2">
            <button
              type="submit"
              className="rounded-md bg-primary px-3 py-2 text-xs font-semibold text-primary-on disabled:opacity-60"
              disabled={ingesting || isDevMode}
            >
              {ingesting ? "Queuing..." : "Queue ingestion"}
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
        <p className="mt-0.5 text-[11px] text-content-muted">
          Scheduler: {runningCount}/1 running · {pendingCount} pending
        </p>

        {retryError ? <p className="mt-2 text-xs text-danger">{retryError}</p> : null}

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
                onRetry={retryRun}
                retrying={retryingRunId === run.id}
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
