import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { apiFetch, isDevMode } from "../api";
import { FIXTURES, getFixtureDeal } from "../data/deals";

const DealsContext = createContext(null);

function parseDeals(collection) {
  return (collection?.features ?? [])
    .map((feature) => ({
      ...feature.properties,
      lat: feature.geometry?.coordinates?.[1] ?? null,
      lng: feature.geometry?.coordinates?.[0] ?? null,
    }))
    .filter((deal) => deal.id && deal.lat != null && deal.lng != null);
}

export function DealsProvider({ children }) {
  const [deals, setDeals] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = isDevMode ? FIXTURES : await apiFetch("/deals?active_only=false&limit=200");
      setDeals(parseDeals(data));
    } catch (e) {
      setError(e.message);
      if (isDevMode) setDeals(parseDeals(FIXTURES));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const value = useMemo(
    () => ({ deals, loading, error, refresh, getDeal: getFixtureDeal }),
    [deals, loading, error, refresh],
  );

  return <DealsContext.Provider value={value}>{children}</DealsContext.Provider>;
}

export function useDeals() {
  const context = useContext(DealsContext);
  if (!context) throw new Error("useDeals must be used within DealsProvider");
  return context;
}