import { useEffect } from "react";

const rawWebApp = typeof window !== "undefined" ? (window.Telegram?.WebApp ?? null) : null;

export const webApp = rawWebApp;
export const initData = rawWebApp?.initData ?? "";
export const initDataUnsafe = rawWebApp?.initDataUnsafe ?? null;
export const themeParams = rawWebApp?.themeParams ?? {};
export const isInTelegram = Boolean(rawWebApp?.initData);

export function initWebApp() {
  if (!rawWebApp) return;
  rawWebApp.ready?.();
  rawWebApp.expand?.();
  applyThemeParams(themeParams);
}

export function applyThemeParams(params) {
  if (!params) return;
  const docStyle = document.documentElement.style;
  const map = {
    "--color-bg": params.bg_color,
    "--color-bg-secondary": params.secondary_bg_color,
    "--color-bg-tertiary": params.section_bg_color,
    "--color-card-bg": params.secondary_bg_color,
    "--color-text": params.text_color,
    "--color-text-secondary": params.subtitle_text_color,
    "--color-text-muted": params.hint_color,
    "--color-primary": params.button_color,
    "--color-primary-hover": params.button_color,
    "--color-on-primary": params.button_text_color,
    "--color-border": params.section_separator_color,
    "--color-negative": params.destructive_text_color,
  };
  for (const [key, value] of Object.entries(map)) {
    if (value) docStyle.setProperty(key, value);
  }
  const scheme = params.color_scheme === "dark" ? "dark" : "light";
  document.documentElement.setAttribute("data-theme", scheme);
}

export function useBackButton(onClick) {
  useEffect(() => {
    const backButton = rawWebApp?.BackButton;
    if (!backButton) return;
    backButton.show();
    const handler = () => onClick?.();
    backButton.onClick(handler);
    return () => {
      backButton.offClick(handler);
      backButton.hide();
    };
  }, [onClick]);
}

export function openExternal(url) {
  if (rawWebApp?.openLink) {
    rawWebApp.openLink(url);
  } else {
    window.open(url, "_blank", "noopener");
  }
}