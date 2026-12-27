import { useEffect, useState } from "react";
import { apiFetch, isDevMode } from "../api";
import AdminTabs from "../components/AdminTabs";
import CenteredMessage from "../components/CenteredMessage";

const inputClass =
  "mt-1 w-full rounded-md border border-border bg-surface px-2.5 py-1.5 text-xs text-content placeholder:text-content-muted";

function fixtureBrands() {
  return [
    {
      id: "brand-1",
      canonical_name: "Shake Shack",
      normalized_name: "shake shack",
      aliases: ["SS"],
      default_outlet_search_query: "Shake Shack Singapore",
      locations_fetched_at: new Date().toISOString(),
      locations_source: "google_places",
      created_at: new Date(Date.now() - 86400000 * 20).toISOString(),
      updated_at: new Date().toISOString(),
      deal_count: 4,
      location_count: 10,
    },
    {
      id: "brand-2",
      canonical_name: "Paris Baguette",
      normalized_name: "paris baguette",
      aliases: [],
      default_outlet_search_query: "Paris Baguette Singapore",
      locations_fetched_at: new Date().toISOString(),
      locations_source: "google_places",
      created_at: new Date(Date.now() - 86400000 * 10).toISOString(),
      updated_at: new Date().toISOString(),
      deal_count: 2,
      location_count: 6,
    },
  ];
}

function formatDateTime(value) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString("en-SG", { dateStyle: "medium", timeStyle: "short" });
}

function Detail({ label, value }) {
  return (
    <div className="min-w-0">
      <dt className="text-content-muted">{label}</dt>
      <dd className="mt-0.5 break-words text-content-secondary">{value || "—"}</dd>
    </div>
  );
}

export default function AdminBrandsPage() {
  const [brands, setBrands] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [query, setQuery] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [expandedId, setExpandedId] = useState(null);
  const [details, setDetails] = useState({});
  const [drafts, setDrafts] = useState({});
  const [savingId, setSavingId] = useState(null);
  const [deletingId, setDeletingId] = useState(null);
  const [createOpen, setCreateOpen] = useState(false);
  const [createDraft, setCreateDraft] = useState({
    canonical_name: "",
    aliases: "",
    default_outlet_search_query: "",
  });
  const [creating, setCreating] = useState(false);
  const [notice, setNotice] = useState(null);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const path = query.trim()
          ? `/admin/brands?q=${encodeURIComponent(query.trim())}&limit=200`
          : "/admin/brands?limit=200";
        const data = isDevMode ? fixtureBrands() : await apiFetch(path);
        if (!cancelled) setBrands(data);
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
  }, [reloadKey, query]);

  async function toggleExpand(brandId) {
    const next = expandedId === brandId ? null : brandId;
    setExpandedId(next);
    if (!next || details[next] || isDevMode) return;
    try {
      const data = await apiFetch(`/admin/brands/${brandId}`);
      setDetails((prev) => ({ ...prev, [brandId]: data }));
      setDrafts((prev) => ({
        ...prev,
        [brandId]: prev[brandId] || {
          canonical_name: data.canonical_name ?? "",
          aliases: (data.aliases || []).join(", "),
          default_outlet_search_query: data.default_outlet_search_query ?? "",
        },
      }));
    } catch (e) {
      setNotice(`Failed to load brand: ${e.message}`);
    }
  }

  function getDraft(brand) {
    return drafts[brand.id] || {
      canonical_name: brand.canonical_name ?? "",
      aliases: (brand.aliases || []).join(", "),
      default_outlet_search_query: brand.default_outlet_search_query ?? "",
    };
  }

  function setDraftField(brandId, key, value) {
    setDrafts((prev) => ({
      ...prev,
      [brandId]: { ...(prev[brandId] || {}), [key]: value },
    }));
    setNotice(null);
  }

  async function saveBrand(brand) {
    const draft = getDraft(brand);
    const canonicalName = draft.canonical_name.trim();
    if (!canonicalName) {
      setNotice("Brand name is required.");
      return;
    }
    const aliases = draft.aliases
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const payload = {
      canonical_name: canonicalName,
      aliases,
      default_outlet_search_query: draft.default_outlet_search_query.trim() || null,
    };
    setSavingId(brand.id);
    setNotice(null);
    try {
      if (!isDevMode) {
        const updated = await apiFetch(`/admin/brands/${brand.id}`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        });
        setDetails((prev) => ({ ...prev, [brand.id]: updated }));
        setBrands((prev) => prev.map((b) => (b.id === brand.id ? { ...b, ...updated } : b)));
      } else {
        setBrands((prev) => prev.map((b) => (b.id === brand.id ? { ...b, ...payload, aliases } : b)));
      }
      setNotice(`Saved ${canonicalName}.`);
    } catch (e) {
      setNotice(`Save failed: ${e.message}`);
    } finally {
      setSavingId(null);
    }
  }

  async function createBrand() {
    const canonicalName = createDraft.canonical_name.trim();
    if (!canonicalName) {
      setNotice("Brand name is required.");
      return;
    }
    const aliases = createDraft.aliases
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const payload = {
      canonical_name: canonicalName,
      aliases,
      default_outlet_search_query: createDraft.default_outlet_search_query.trim() || null,
    };
    setCreating(true);
    setNotice(null);
    try {
      if (isDevMode) {
        setBrands((prev) => [
          {
            id: `brand-${Date.now()}`,
            ...payload,
            deal_count: 0,
            location_count: 0,
            created_at: new Date().toISOString(),
            updated_at: new Date().toISOString(),
          },
          ...prev,
        ]);
      } else {
        const created = await apiFetch("/admin/brands", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        setBrands((prev) => [
          {
            ...created,
            deal_count: 0,
            location_count: 0,
          },
          ...prev,
        ]);
      }
      setCreateDraft({ canonical_name: "", aliases: "", default_outlet_search_query: "" });
      setCreateOpen(false);
      setNotice(`Created ${canonicalName}.`);
    } catch (e) {
      setNotice(`Create failed: ${e.message}`);
    } finally {
      setCreating(false);
    }
  }

  async function deleteBrand(brand) {
    const dealCount = brand.deal_count ?? 0;
    const outletCount = brand.location_count ?? 0;
    const warning = dealCount
      ? ` Delete will unlink ${dealCount} deal${dealCount === 1 ? "" : "s"} from this brand.`
      : "";
    const outletWarning = outletCount
      ? ` Cached outlets (${outletCount}) will be deleted.`
      : "";
    if (!window.confirm(`Delete brand "${brand.canonical_name}"?${warning}${outletWarning}`)) {
      return;
    }
    setDeletingId(brand.id);
    setNotice(null);
    try {
      if (!isDevMode) {
        await apiFetch(`/admin/brands/${brand.id}`, { method: "DELETE" });
      }
      setBrands((prev) => prev.filter((b) => b.id !== brand.id));
      setDetails((prev) => {
        const next = { ...prev };
        delete next[brand.id];
        return next;
      });
      setDrafts((prev) => {
        const next = { ...prev };
        delete next[brand.id];
        return next;
      });
      if (expandedId === brand.id) setExpandedId(null);
      setNotice(`Deleted ${brand.canonical_name}.`);
    } catch (e) {
      setNotice(`Delete failed: ${e.message}`);
    } finally {
      setDeletingId(null);
    }
  }

  return (
    <div className="px-3 py-3">
      <AdminTabs />
      <div className="mb-4 flex flex-col gap-2">
        <div className="flex items-center justify-between gap-3">
          <div>
            <h1 className="text-base font-bold text-content">Brands</h1>
            <p className="text-xs text-content-muted">Canonical brands created during ingestion.</p>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <button
              type="button"
              className="rounded-md bg-primary px-2.5 py-1.5 text-xs font-medium text-primary-on"
              onClick={() => {
                setCreateOpen((open) => !open);
                setNotice(null);
              }}
            >
              {createOpen ? "Cancel" : "Add brand"}
            </button>
            <button
              type="button"
              className="rounded-md border border-border bg-surface px-2.5 py-1.5 text-xs font-medium text-content-secondary"
              onClick={() => setReloadKey((k) => k + 1)}
            >
              Reload
            </button>
          </div>
        </div>
        <input
          className={inputClass}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search brand name / alias"
        />
        {createOpen ? (
          <div className="rounded-lg border border-border bg-card p-3">
            <p className="mb-2 text-xs font-semibold text-content">New brand</p>
            <div className="space-y-2">
              <label className="block">
                <span className="text-[11px] font-semibold text-content-secondary">Canonical name</span>
                <input
                  className={inputClass}
                  value={createDraft.canonical_name}
                  onChange={(e) =>
                    setCreateDraft((prev) => ({ ...prev, canonical_name: e.target.value }))
                  }
                  placeholder="e.g. Shake Shack"
                />
              </label>
              <label className="block">
                <span className="text-[11px] font-semibold text-content-secondary">Aliases (comma-separated)</span>
                <input
                  className={inputClass}
                  value={createDraft.aliases}
                  onChange={(e) => setCreateDraft((prev) => ({ ...prev, aliases: e.target.value }))}
                />
              </label>
              <label className="block">
                <span className="text-[11px] font-semibold text-content-secondary">Default outlet search query</span>
                <input
                  className={inputClass}
                  value={createDraft.default_outlet_search_query}
                  onChange={(e) =>
                    setCreateDraft((prev) => ({ ...prev, default_outlet_search_query: e.target.value }))
                  }
                />
              </label>
              <button
                type="button"
                className="rounded-md bg-primary px-3 py-1.5 text-xs font-medium text-primary-on disabled:opacity-60"
                disabled={creating}
                onClick={createBrand}
              >
                {creating ? "Creating..." : "Create brand"}
              </button>
            </div>
          </div>
        ) : null}
      </div>

      {notice ? (
        <div className="mb-3 rounded-md border border-border bg-surface px-3 py-2 text-xs text-content-secondary">
          {notice}
        </div>
      ) : null}
      {loading ? <CenteredMessage text="Loading brands..." /> : null}
      {!loading && error ? <CenteredMessage text={`Admin access failed: ${error}`} /> : null}
      {!loading && !error && brands.length === 0 ? <CenteredMessage text="No brands found" /> : null}

      <div className="space-y-3">
        {brands.map((brand) => {
          const expanded = expandedId === brand.id;
          const detail = details[brand.id] || brand;
          const draft = getDraft(detail);
          const locations = detail.locations || [];
          return (
            <article key={brand.id} className="rounded-lg border border-border bg-card p-3">
              <button type="button" className="w-full text-left" onClick={() => toggleExpand(brand.id)}>
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <h2 className="text-sm font-semibold text-content">{brand.canonical_name}</h2>
                    <p className="mt-0.5 text-[11px] text-content-muted">{brand.normalized_name}</p>
                  </div>
                  <div className="shrink-0 text-right text-[11px] text-content-muted">
                    <div>{brand.deal_count} deal{brand.deal_count === 1 ? "" : "s"}</div>
                    <div>{brand.location_count} outlet{brand.location_count === 1 ? "" : "s"}</div>
                  </div>
                </div>
                {brand.aliases?.length ? (
                  <p className="mt-1 text-[11px] text-content-secondary">Aliases: {brand.aliases.join(", ")}</p>
                ) : null}
              </button>

              {expanded ? (
                <div className="mt-3 border-t border-border pt-3">
                  <div className="grid grid-cols-2 gap-x-3 gap-y-2 text-[11px]">
                    <Detail label="Created" value={formatDateTime(brand.created_at)} />
                    <Detail label="Updated" value={formatDateTime(brand.updated_at)} />
                    <Detail label="Locations source" value={brand.locations_source || "—"} />
                    <Detail label="Locations fetched" value={formatDateTime(brand.locations_fetched_at)} />
                  </div>

                  <div className="mt-3 space-y-2">
                    <label className="block">
                      <span className="text-[11px] font-semibold text-content-secondary">Canonical name</span>
                      <input className={inputClass} value={draft.canonical_name}
                        onChange={(e) => setDraftField(brand.id, "canonical_name", e.target.value)} />
                    </label>
                    <label className="block">
                      <span className="text-[11px] font-semibold text-content-secondary">Aliases (comma-separated)</span>
                      <input className={inputClass} value={draft.aliases}
                        onChange={(e) => setDraftField(brand.id, "aliases", e.target.value)} />
                    </label>
                    <label className="block">
                      <span className="text-[11px] font-semibold text-content-secondary">Default outlet search query</span>
                      <input className={inputClass} value={draft.default_outlet_search_query}
                        onChange={(e) => setDraftField(brand.id, "default_outlet_search_query", e.target.value)} />
                    </label>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        className="rounded-md bg-primary px-3 py-1.5 text-xs font-medium text-primary-on disabled:opacity-60"
                        disabled={savingId === brand.id}
                        onClick={() => saveBrand(detail)}
                      >
                        {savingId === brand.id ? "Saving..." : "Save brand"}
                      </button>
                      <button
                        type="button"
                        className="rounded-md border border-border bg-surface px-2.5 py-1.5 text-xs font-medium text-danger disabled:opacity-60"
                        disabled={deletingId === brand.id}
                        onClick={() => deleteBrand(brand)}
                      >
                        {deletingId === brand.id ? "Deleting..." : "Delete brand"}
                      </button>
                      <span className="text-[11px] text-content-muted">Renaming updates normalized name.</span>
                    </div>
                  </div>

                  <div className="mt-3">
                    <p className="text-[11px] font-semibold text-content-secondary">Known outlets ({locations.length})</p>
                    {locations.length ? (
                      <ul className="mt-1 space-y-1">
                        {locations.slice(0, 30).map((loc) => (
                          <li key={loc.id} className="text-[11px] text-content-muted">
                            <span className={loc.is_active ? "text-content-secondary" : "line-through"}>
                              {loc.venue_name || "Unnamed outlet"}
                            </span>
                            {loc.address ? <span> — {loc.address}</span> : null}
                            {!loc.is_active ? <span> (inactive)</span> : null}
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="mt-1 text-[11px] text-content-muted">
                        {isDevMode ? "No fixture locations." : "Expand loads details."}
                      </p>
                    )}
                  </div>
                </div>
              ) : null}
            </article>
          );
        })}
      </div>
    </div>
  );
}
