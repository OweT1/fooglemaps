import { initData } from "./telegram/webApp";

function devFlagEnabled() {
  const href = window.location.href;
  const afterQuestion = href.includes("?") ? href.slice(href.indexOf("?") + 1) : "";
  const query = afterQuestion.split("#")[0];
  const dev = new URLSearchParams(query).get("dev");
  return dev === "1" || dev === "true";
}

export const isDevMode = devFlagEnabled();

export async function apiFetch(path, options = {}) {
  const headers = new Headers(options.headers || {});
  headers.set("Content-Type", "application/json");
  if (initData) {
    headers.set("X-Telegram-Init-Data", initData);
  }
  const res = await fetch(`/api${path}`, { ...options, headers });
  if (!res.ok) {
    throw new Error(`API ${res.status} for ${path}`);
  }
  return res.status === 204 ? null : res.json();
}