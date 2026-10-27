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

export default function StatusPage() {
  const { t } = useTranslation();
  return (
    <>
      <h1>{t("status.heading")}</h1>
      <ul>
        {SERVICES.map((s) => (
          <ServiceRow key={s.name} {...s} />
        ))}
      </ul>
    </>
  );
}
