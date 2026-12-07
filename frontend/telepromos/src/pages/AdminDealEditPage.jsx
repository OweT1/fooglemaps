import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { apiFetch, isDevMode } from "../api";
import { getFixtureDeal } from "../data/deals";
import CenteredMessage from "../components/CenteredMessage";
import { openExternal, useBackButton } from "../telegram/webApp";
import { DEAL_CATEGORIES } from "../utils/deal";

const inputClass =
  "mt-1 w-full rounded-md border border-border bg-surface px-3 py-2 text-sm text-content placeholder:text-content-muted";

function pad(value) {
  return String(value).padStart(2, "0");
}

function toInputValue(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return `${date.getUTCFullYear()}-${pad(date.getUTCMonth() + 1)}-${pad(
    date.getUTCDate(),
  )}T${pad(date.getUTCHours())}:${pad(date.getUTCMinutes())}`;
}

function fromInputValue(value) {
  if (!value) return null;
  const date = new Date(`${value}:00Z`);
  if (Number.isNaN(date.getTime())) return null;
  return date.toISOString();
}

function toForm(deal) {
  return {
    title: deal.title ?? "",
    description: deal.description ?? "",
    venue_name: deal.venue_name ?? "",
    category: DEAL_CATEGORIES.some((item) => item.key === deal.category)
      ? deal.category
      : "others",
    address: deal.address ?? "",
    lat: deal.lat == null ? "" : String(deal.lat),
    lng: deal.lng == null ? "" : String(deal.lng),
    discount_text: deal.discount_text ?? "",
    pct_off: deal.pct_off == null ? "" : String(deal.pct_off),
    valid_from: toInputValue(deal.valid_from),
    valid_until: toInputValue(deal.valid_until),
    terms: deal.terms ?? "",
  };
}

function formatDateTime(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString("en-SG", { dateStyle: "medium", timeStyle: "short" });
}

function Field({ label, hint, children }) {
  return (
    <label className="block">
      <span className="text-xs font-semibold text-content-secondary">{label}</span>
      {children}
      {hint ? <span className="mt-1 block text-[11px] text-content-muted">{hint}</span> : null}
    </label>
  );
}

export default function AdminDealEditPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [deal, setDeal] = useState(null);
  const [form, setForm] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const [message, setMessage] = useState(null);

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
        const data = isDevMode ? getFixtureDeal(id) : await apiFetch(`/admin/deals/${id}`);
        if (cancelled) return;
        if (!data) {
          setError("Deal not found");
          return;
        }
        const normalized = { ...data, updated_at: data.updated_at ?? data.created_at ?? null };
        setDeal(normalized);
        setForm(toForm(normalized));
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
  }, [id]);

  function setField(key, value) {
    setForm((prev) => ({ ...prev, [key]: value }));
    setMessage(null);
  }

  function buildPayload() {
    const title = form.title.trim();
    const venueName = form.venue_name.trim();
    if (!title || !venueName) {
      setError("Title and venue name are required");
      return null;
    }

    let pctOff = null;
    if (form.pct_off !== "") {
      pctOff = Number(form.pct_off);
      if (!Number.isInteger(pctOff) || pctOff < 0 || pctOff > 100) {
        setError("Percent off must be a whole number from 0 to 100");
        return null;
      }
    }

    const latFilled = form.lat !== "";
    const lngFilled = form.lng !== "";
    const hadCoordinates = deal.lat != null || deal.lng != null;
    const payload = {
      title,
      venue_name: venueName,
      category: form.category,
      description: form.description.trim() || null,
      address: form.address.trim() || null,
      discount_text: form.discount_text.trim() || null,
      pct_off: pctOff,
      valid_from: fromInputValue(form.valid_from),
      valid_until: fromInputValue(form.valid_until),
      terms: form.terms.trim() || null,
    };

    if (latFilled || lngFilled) {
      if (!latFilled || !lngFilled) {
        setError("Enter both latitude and longitude, or leave both blank");
        return null;
      }
      const lat = Number(form.lat);
      const lng = Number(form.lng);
      if (!Number.isFinite(lat) || lat < -90 || lat > 90) {
        setError("Latitude must be between -90 and 90");
        return null;
      }
      if (!Number.isFinite(lng) || lng < -180 || lng > 180) {
        setError("Longitude must be between -180 and 180");
        return null;
      }
      payload.lat = lat;
      payload.lng = lng;
    } else if (hadCoordinates) {
      payload.lat = null;
      payload.lng = null;
    }

    if (payload.valid_from && payload.valid_until && payload.valid_from > payload.valid_until) {
      setError("Valid from must be before valid until");
      return null;
    }

    return payload;
  }

  async function save(event) {
    event.preventDefault();
    setError(null);
    setMessage(null);
    const payload = buildPayload();
    if (!payload) return;

    setSaving(true);
    try {
      if (isDevMode) {
        const updated = {
          ...deal,
          ...payload,
          lat: "lat" in payload ? payload.lat : deal.lat,
          lng: "lng" in payload ? payload.lng : deal.lng,
          updated_at: new Date().toISOString(),
        };
        setDeal(updated);
        setForm(toForm(updated));
        setMessage("Saved locally in dev mode");
      } else {
        const data = await apiFetch(`/admin/deals/${id}`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        });
        setDeal(data);
        setForm(toForm(data));
        setMessage("Deal saved");
      }
      navigate("/admin/deals", { replace: true });
    } catch (e) {
      setError(e.message);
    } finally {
      setSaving(false);
    }
  }

  if (loading) return <CenteredMessage text="Loading deal..." />;

  if (error && !deal) {
    return (
      <CenteredMessage text={error}>
        <button className="text-xs text-primary font-medium" onClick={() => navigate(-1)}>
          Back to deals
        </button>
      </CenteredMessage>
    );
  }

  return (
    <div className="px-4 pt-4 pb-8">
      <button className="mb-3 text-sm text-content-secondary" onClick={() => navigate(-1)}>
        <span className="font-medium text-primary">&lt;</span> Back
      </button>

      <h1 className="text-lg font-bold text-content">Edit deal</h1>
      <p className="mt-0.5 text-xs text-content-muted">{deal.id}</p>

      <form onSubmit={save} className="mt-4 flex flex-col gap-4">
        <section className="rounded-lg border border-border bg-card p-4">
          <h2 className="text-xs font-bold uppercase tracking-wide text-content-muted">
            Basics
          </h2>
          <div className="mt-3 flex flex-col gap-3">
            <Field label="Title">
              <input
                className={inputClass}
                value={form.title}
                onChange={(event) => setField("title", event.target.value)}
                maxLength={500}
              />
            </Field>
            <Field label="Venue name">
              <input
                className={inputClass}
                value={form.venue_name}
                onChange={(event) => setField("venue_name", event.target.value)}
                maxLength={500}
              />
            </Field>
            <Field label="Category">
              <select
                className={inputClass}
                value={form.category}
                onChange={(event) => setField("category", event.target.value)}
              >
                {DEAL_CATEGORIES.map((item) => (
                  <option key={item.key} value={item.key}>
                    {item.label}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Description">
              <textarea
                className={inputClass}
                rows={3}
                value={form.description}
                onChange={(event) => setField("description", event.target.value)}
              />
            </Field>
            <Field label="Address">
              <input
                className={inputClass}
                value={form.address}
                onChange={(event) => setField("address", event.target.value)}
              />
            </Field>
          </div>
        </section>

        <section className="rounded-lg border border-border bg-card p-4">
          <h2 className="text-xs font-bold uppercase tracking-wide text-content-muted">
            Offer
          </h2>
          <div className="mt-3 flex flex-col gap-3">
            <Field label="Discount text">
              <input
                className={inputClass}
                value={form.discount_text}
                onChange={(event) => setField("discount_text", event.target.value)}
              />
            </Field>
            <Field label="Percent off" hint="Use a whole number from 0 to 100">
              <input
                type="number"
                className={inputClass}
                value={form.pct_off}
                onChange={(event) => setField("pct_off", event.target.value)}
                min={0}
                max={100}
                step={1}
              />
            </Field>
            <Field label="Terms">
              <textarea
                className={inputClass}
                rows={3}
                value={form.terms}
                onChange={(event) => setField("terms", event.target.value)}
              />
            </Field>
          </div>
        </section>

        <section className="rounded-lg border border-border bg-card p-4">
          <h2 className="text-xs font-bold uppercase tracking-wide text-content-muted">
            Validity
          </h2>
          <div className="mt-3 flex flex-col gap-3">
            <Field label="Valid from" hint="Dates are entered and stored in UTC">
              <input
                type="datetime-local"
                step={60}
                className={inputClass}
                value={form.valid_from}
                onChange={(event) => setField("valid_from", event.target.value)}
              />
            </Field>
            <Field label="Valid until">
              <input
                type="datetime-local"
                step={60}
                className={inputClass}
                value={form.valid_until}
                onChange={(event) => setField("valid_until", event.target.value)}
              />
            </Field>
          </div>
        </section>

        <section className="rounded-lg border border-border bg-card p-4">
          <h2 className="text-xs font-bold uppercase tracking-wide text-content-muted">
            Coordinates
          </h2>
          <div className="mt-3 flex flex-col gap-3">
            <Field label="Latitude">
              <input
                type="number"
                className={inputClass}
                value={form.lat}
                onChange={(event) => setField("lat", event.target.value)}
                min={-90}
                max={90}
                step="any"
              />
            </Field>
            <Field label="Longitude">
              <input
                type="number"
                className={inputClass}
                value={form.lng}
                onChange={(event) => setField("lng", event.target.value)}
                min={-180}
                max={180}
                step="any"
              />
            </Field>
            <p className="text-[11px] text-content-muted">
              Leave both blank to clear the map location.
            </p>
          </div>
        </section>

        <section className="rounded-lg border border-border bg-card p-4">
          <h2 className="text-xs font-bold uppercase tracking-wide text-content-muted">
            Source & metadata
          </h2>
          <dl className="mt-3 grid grid-cols-1 gap-2 text-xs">
            <div>
              <dt className="text-content-muted">Source post</dt>
              <dd className="mt-0.5 break-all text-content-secondary">
                {deal.source_post_url ? (
                  <button
                    type="button"
                    className="text-primary font-medium"
                    onClick={() => openExternal(deal.source_post_url)}
                  >
                    Open on Instagram
                  </button>
                ) : (
                  deal.source_post_id || "—"
                )}
              </dd>
            </div>
            <div>
              <dt className="text-content-muted">Created</dt>
              <dd className="mt-0.5 text-content-secondary">
                {formatDateTime(deal.created_at)}
              </dd>
            </div>
            <div>
              <dt className="text-content-muted">Updated</dt>
              <dd className="mt-0.5 text-content-secondary">
                {formatDateTime(deal.updated_at)}
              </dd>
            </div>
          </dl>
        </section>

        {message ? <p className="text-xs font-medium text-success">{message}</p> : null}
        {error ? <p className="text-xs font-medium text-danger">{error}</p> : null}

        <button
          type="submit"
          disabled={saving}
          className="w-full rounded-md px-4 py-3 text-sm font-semibold disabled:opacity-60"
          style={{ color: "var(--color-on-primary)", background: "var(--color-primary)" }}
        >
          {saving ? "Saving..." : "Save changes"}
        </button>

        {isDevMode ? (
          <p className="text-center text-[11px] text-content-muted">
            Dev mode: edits stay in this page only
          </p>
        ) : null}
      </form>
    </div>
  );
}
