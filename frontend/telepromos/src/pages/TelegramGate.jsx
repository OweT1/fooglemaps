import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { apiFetch } from "../api";
import { openExternal } from "../telegram/webApp";

export default function TelegramGate() {
  const location = useLocation();
  const params = new URLSearchParams(location.search);
  const deepLink = params.get("tgWebAppStartParam");
  const [botUsername, setBotUsername] = useState("");

  useEffect(() => {
    let active = true;
    apiFetch("/config")
      .then((config) => {
        if (active && config?.telegram_bot_username) {
          setBotUsername(config.telegram_bot_username);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  function openInTelegram() {
    const handle = botUsername.replace(/^@+/, "");
    if (!handle) return;
    const botUrl = `https://t.me/${encodeURIComponent(handle)}`;
    if (deepLink) {
      openExternal(`${botUrl}?startapp=${encodeURIComponent(deepLink)}`);
    } else {
      openExternal(botUrl);
    }
  }

  return (
    <div className="app-shell flex items-center justify-center px-6">
      <div className="text-center">
        <div className="text-2xl font-bold">TelePromos</div>
        <p className="mt-3 text-sm text-content-secondary leading-relaxed">
          Food deals across Singapore, sent to your Telegram.
        </p>
        <p className="mt-2 text-xs text-content-muted">
          This Mini App only works inside Telegram.
        </p>
        <button
          className="mt-6 w-full max-w-xs rounded-md px-4 py-3 text-sm font-semibold disabled:cursor-not-allowed disabled:opacity-60"
          style={{
            color: "var(--color-on-primary)",
            background: "var(--color-primary)",
          }}
          onClick={openInTelegram}
          disabled={!botUsername}
        >
          Open in Telegram
        </button>
        <p className="mt-3 text-[11px] text-content-muted">
          Prefer testing in the browser? Add{" "}
          <code className="text-primary">?dev=1</code> to the URL.
        </p>
      </div>
    </div>
  );
}
