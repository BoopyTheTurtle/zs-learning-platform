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
    <div>
      <span className="grow mono">{name}</span>
      <span className={`badge ${state === "ok" ? "badge-ok" : state === "down" ? "badge-crit" : ""}`}>{t(`status.${state}`)}</span>
    </div>
  );
}

export default function StatusPage() {
  const { t } = useTranslation();
  return (
    <>
      <div className="desk-head">
        <h1>{t("status.heading")}</h1>
      </div>
      <div className="desk-body">
        <div className="list-rows">
          {SERVICES.map((s) => (
            <ServiceRow key={s.name} {...s} />
          ))}
        </div>
      </div>
    </>
  );
}
