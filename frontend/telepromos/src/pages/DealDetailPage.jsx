import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { apiFetch, isDevMode } from "../api";
import DealBadge from "../components/DealBadge";
import BookmarkButton from "../components/BookmarkButton";
import CenteredMessage from "../components/CenteredMessage";
import { useDeals } from "../context/DealsContext";
import { dealDuration, dealStatus, startsIn } from "../utils/deal";
import { openExternal, useBackButton } from "../telegram/webApp";

export default function DealDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { getDeal } = useDeals();
  const [deal, setDeal] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useBackButton(
    useCallback(() => {
      navigate(-1);
    }, [navigate]),
  );

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const data = isDevMode
          ? getDeal(id)
          : await apiFetch(`/deals/${id}`);
        if (cancelled) return;
        if (!data) {
          setError("Deal not found");
        } else {
          setDeal(data);
        }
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
  }, [id, getDeal]);

  if (loading) return <CenteredMessage text="Loading deal..." />;
  if (error) {
    return (
      <CenteredMessage text={error}>
        <button
          className="text-xs text-primary font-medium"
          onClick={() => navigate("/deals")}
        >
          Back to deals
        </button>
      </CenteredMessage>
    );
  }

  const status = dealStatus(deal);
  const statusLabel =
    status === "active" ? "Active" : status === "upcoming" ? startsIn(deal) : "Expired";
  const tint = status === "active" ? "--color-success" : "--color-primary";

  return (
    <div className="px-4 pt-4 pb-8">
      <button
        className="mb-3 text-sm text-content-secondary"
        onClick={() => navigate(-1)}
      >
        <span className="font-medium text-primary">&lt;</span> Back
      </button>

      <div className="flex items-start gap-4">
        <DealBadge deal={deal} />
        <div className="flex-1 min-w-0">
          <h1 className="text-lg font-bold text-content leading-snug">{deal.title}</h1>
          <p className="mt-0.5 text-sm text-content-secondary">{deal.venue_name}</p>
          {!deal.locations?.length && deal.address ? (
            <p className="text-xs text-content-muted">{deal.address}</p>
          ) : null}
        </div>
        <BookmarkButton deal={deal} className="mt-0.5 shrink-0" />
      </div>

      <div className="mt-4 flex flex-col gap-2">
        <span
          className="inline-flex self-start text-xs font-medium px-2.5 py-1 rounded-md"
          style={{
            color: status === "expired" ? "var(--color-text-muted)" : `var(${tint})`,
            background:
              status === "expired"
                ? "transparent"
                : `color-mix(in srgb, var(${tint}) 12%, transparent)`,
          }}
        >
          {statusLabel}
        </span>
      </div>

      {deal.description ? (
        <p className="mt-4 text-sm text-content-secondary leading-relaxed">
          {deal.description}
        </p>
      ) : null}

      <section className="mt-5 flex flex-col gap-2">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-content-muted">
          Validity
        </h2>
        <div className="flex items-center justify-between border border-border rounded-lg bg-card px-3 py-2.5">
          <span>{dealDuration(deal)}</span>
        </div>
      </section>

      {deal.terms ? (
        <section className="mt-5 flex flex-col gap-2">
          <h2 className="text-xs font-semibold uppercase tracking-wide text-content-muted">
            Terms
          </h2>
          <p className="text-sm text-content-secondary leading-relaxed">{deal.terms}</p>
        </section>
      ) : null}

      {deal.source_post_url ? (
        <button
          className="mt-5 w-full rounded-md px-4 py-3 text-sm font-semibold"
          style={{
            color: "var(--color-on-primary)",
            background: "var(--color-primary)",
          }}
          onClick={() => openExternal(deal.source_post_url)}
        >
          View source post
        </button>
      ) : null}

      {isDevMode ? (
        <p className="mt-4 text-[11px] text-center text-content-muted">
          Dev mode: showing fixture data
        </p>
      ) : null}
    </div>
  );
}