export function initEruda() {
  const href = window.location.href;
  const enabled = /[?&#]eruda=1(&|#|$)/.test(href);
  if (!enabled) return;
  const script = document.createElement("script");
  script.src = "https://cdn.jsdelivr.net/npm/eruda";
  script.onload = () => window.eruda?.init?.();
  document.head.appendChild(script);
}