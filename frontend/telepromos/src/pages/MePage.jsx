import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiFetch, isDevMode } from "../api";
import { initDataUnsafe, webApp } from "../telegram/webApp";

function Avatar({ user }) {
  if (!user) return null;
  const initials = `${user.first_name ?? ""} ${user.last_name ?? ""}`
    .trim()
    .split(/\s+/)
    .map((part) => part[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();
  return (
    <div
      className="flex items-center justify-center h-16 w-16 rounded-full text-lg font-bold"
      style={{ color: "var(--color-on-primary)", background: "var(--color-primary)" }}
    >
      {initials || "?"}
    </div>
  );
}

function Toggle({ checked, onChange }) {
  return (
    <div
      role="switch"
      aria-checked={checked}
      className="toggle-track"
      style={{ background: checked ? "var(--color-primary)" : "var(--color-bg-tertiary)" }}
      onClick={() => onChange(!checked)}
    >
      <div
        className="toggle-knob"
        style={{ transform: checked ? "translateX(20px)" : "translateX(0)" }}
      />
    </div>
  );
}

export default function MePage() {
  const navigate = useNavigate();
  const user = initDataUnsafe?.user ?? null;
  const [notify, setNotify] = useState(false);
  const [isAdmin, setIsAdmin] = useState(isDevMode);
  const [loading, setLoading] = useState(!isDevMode);

  useEffect(() => {
    if (isDevMode) return;
    let cancelled = false;
    apiFetch("/me")
      .then((data) => {
        if (!cancelled) {
          setNotify(Boolean(data?.notify_enabled));
          setIsAdmin(Boolean(data?.is_admin));
        }
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  function setNotifyPreference(next) {
    setNotify(next);
    if (isDevMode) return;
    apiFetch("/me/notifications", {
      method: "PUT",
      body: JSON.stringify({ notify_enabled: next }),
    }).catch(() => {
      setNotify((prev) => !prev);
    });
  }

  return (
    <div className="px-4 pt-4 pb-6">
      <h1 className="text-lg font-bold text-content mb-4">Me</h1>

      <div className="flex items-center gap-4 p-4 rounded-lg border border-border bg-card">
        <Avatar user={user} />
        <div className="flex-1 min-w-0">
          <div className="text-sm font-semibold text-content">
            {user?.first_name ?? "Telegram user"}
          </div>
          {user && user.username ? (
            <div className="text-xs text-content-muted">@{user.username}</div>
          ) : null}
          <div className="text-[11px] text-content-muted mt-0.5">via Telegram Mini App</div>
        </div>
      </div>

      <section className="mt-4 rounded-lg border border-border bg-card">
        <div className="flex items-center justify-between px-4 py-3.5">
          <div>
            <div className="text-sm font-medium text-content">Deal notifications</div>
            <div className="text-xs text-content-muted mt-0.5">
              Get a message when new deals are added
            </div>
          </div>
          {loading ? (
            <div className="text-xs text-content-muted">Saving...</div>
          ) : (
            <Toggle checked={notify} onChange={setNotifyPreference} />
          )}
        </div>
      </section>

      {isAdmin ? (
        <>
          <section className="mt-4 rounded-lg border border-border bg-card">
            <button
              type="button"
              className="flex w-full items-center justify-between px-4 py-3.5 text-left"
              onClick={() => navigate("/admin/deals")}
            >
              <div>
                <div className="text-sm font-medium text-content">Deals admin</div>
                <div className="text-xs text-content-muted mt-0.5">
                  Open the deal management page
                </div>
              </div>
              <span
                className="flex h-8 w-8 items-center justify-center rounded-md border border-border text-content-secondary"
                aria-hidden="true"
              >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M7 17 17 7" />
                  <path d="M7 7h10v10" />
                </svg>
              </span>
            </button>
          </section>

          <section className="mt-4 rounded-lg border border-border bg-card">
            <button
              type="button"
              className="flex w-full items-center justify-between px-4 py-3.5 text-left"
              onClick={() => navigate("/admin/ingestion")}
            >
              <div>
                <div className="text-sm font-medium text-content">Data ingestion</div>
                <div className="text-xs text-content-muted mt-0.5">
                  Run ingestion and review past runs
                </div>
              </div>
              <span
                className="flex h-8 w-8 items-center justify-center rounded-md border border-border text-content-secondary"
                aria-hidden="true"
              >
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M7 17 17 7" />
                  <path d="M7 7h10v10" />
                </svg>
              </span>
            </button>
          </section>
        </>
      ) : null}

      {isDevMode ? (
        <p className="mt-4 text-[11px] text-center text-content-muted">
          Dev mode: showing fixture data
        </p>
      ) : null}

      {webApp ? (
        <p className="mt-6 text-[11px] text-center text-content-muted">
          Mini App v0.2.0
        </p>
      ) : null}
    </div>
  );
}