import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

type State = "checking" | "ok" | "down";

const SERVICES = [
  { name: "core", url: "/api/core/health" },
  { name: "knowledge", url: "/api/knowledge/health" },
  { name: "ai-gateway", url: "/api/gateway/health" },
];

function useHealth(url: string): State {
  const [state, setState] = useState<State>("checking");
  useEffect(() => {
    fetch(url)
      .then((r) => setState(r.ok ? "ok" : "down"))
      .catch(() => setState("down"));
  }, [url]);
  return state;
}

function ServiceRow({ name, url }: { name: string; url: string }) {
  const { t } = useTranslation();
  const state = useHealth(url);
  return (
    <li>
      {name}: {t(`status.${state}`)}
    </li>
  );
}

export default function App() {
  const { t, i18n } = useTranslation();
  return (
    <main style={{ maxWidth: 640, margin: "2rem auto", padding: "0 1rem", fontFamily: "sans-serif" }}>
      <h1>{t("app.title")}</h1>
      <p>{t("app.subtitle")}</p>
      <label>
        {t("language.label")}{" "}
        <select value={i18n.language} onChange={(e) => i18n.changeLanguage(e.target.value)}>
          <option value="lv">{t("language.lv")}</option>
          <option value="en">{t("language.en")}</option>
        </select>
      </label>
      <h2>{t("status.heading")}</h2>
      <ul>
        {SERVICES.map((s) => (
          <ServiceRow key={s.name} {...s} />
        ))}
      </ul>
    </main>
  );
}
