import { useEffect, useState } from "react";
import { apiFetch, isDevMode } from "../api";
import CenteredMessage from "./CenteredMessage";

export default function AdminRoute({ children }) {
  const [state, setState] = useState({ loading: !isDevMode, allowed: isDevMode });

  useEffect(() => {
    if (isDevMode) return;
    let cancelled = false;
    apiFetch("/me")
      .then((data) => {
        if (!cancelled) {
          setState({ loading: false, allowed: Boolean(data?.is_admin) });
        }
      })
      .catch(() => {
        if (!cancelled) {
          setState({ loading: false, allowed: false });
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (state.loading) {
    return <CenteredMessage text="Checking admin access..." />;
  }

  if (!state.allowed) {
    return <CenteredMessage text="Admin access required" />;
  }

  return children;
}
