import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { apiFetch, isDevMode } from "../api";
import { parseDeals } from "../utils/deal";
import { useDeals } from "./DealsContext";

const STORAGE_KEY = "telepromos:bookmarks";

function loadIds() {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    return new Set(Array.isArray(parsed) ? parsed.map(String) : []);
  } catch {
    return new Set();
  }
}

function saveIds(ids) {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify([...ids]));
  } catch {
    // ignore storage failures (private mode / quota)
  }
}

const BookmarksContext = createContext(null);

export function BookmarksProvider({ children }) {
  const { deals } = useDeals();
  const [ids, setIds] = useState(() => (isDevMode ? loadIds() : new Set()));
  const [serverBookmarks, setServerBookmarks] = useState([]);
  const [loading, setLoading] = useState(!isDevMode);
  const [error, setError] = useState(null);

  const refresh = useCallback(async () => {
    if (isDevMode) {
      setIds(loadIds());
      setError(null);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const data = await apiFetch("/me/bookmarks");
      const parsed = parseDeals(data);
      setServerBookmarks(parsed);
      setIds(new Set(parsed.map((deal) => String(deal.id))));
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const bookmarks = useMemo(
    () => (isDevMode ? deals.filter((deal) => ids.has(String(deal.id))) : serverBookmarks),
    [deals, ids, serverBookmarks],
  );

  const isBookmarked = useCallback((id) => ids.has(String(id)), [ids]);

  const toggleBookmark = useCallback(
    async (deal) => {
      const id = String(deal.id);
      const saving = !ids.has(id);

      const prevIds = ids;
      const prevBookmarks = serverBookmarks;
      const nextIds = new Set(ids);
      if (saving) nextIds.add(id);
      else nextIds.delete(id);
      setIds(nextIds);

      const nextBookmarks = saving
        ? [deal, ...serverBookmarks.filter((b) => String(b.id) !== id)]
        : serverBookmarks.filter((b) => String(b.id) !== id);
      setServerBookmarks(nextBookmarks);

      if (isDevMode) {
        saveIds(nextIds);
        return true;
      }

      try {
        if (saving) {
          await apiFetch(`/me/bookmarks/${encodeURIComponent(id)}`, { method: "PUT" });
        } else {
          await apiFetch(`/me/bookmarks/${encodeURIComponent(id)}`, { method: "DELETE" });
        }
        return true;
      } catch (e) {
        setIds(prevIds);
        setServerBookmarks(prevBookmarks);
        setError(e.message);
        return false;
      }
    },
    [ids, serverBookmarks],
  );

  const value = useMemo(
    () => ({ bookmarks, ids, loading, error, refresh, isBookmarked, toggleBookmark }),
    [bookmarks, ids, loading, error, refresh, isBookmarked, toggleBookmark],
  );

  return <BookmarksContext.Provider value={value}>{children}</BookmarksContext.Provider>;
}

export function useBookmarks() {
  const context = useContext(BookmarksContext);
  if (!context) throw new Error("useBookmarks must be used within BookmarksProvider");
  return context;
}
