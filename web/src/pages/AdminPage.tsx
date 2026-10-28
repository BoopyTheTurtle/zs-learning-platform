import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";
import { useCoreGet } from "../auth/useCoreGet";

/**
 * The administrator holds access management and the AI switch, and never sees learner answers or
 * results (PRN-09, SEC-19). Switching the AI off hides the assistant; lessons and tests keep
 * working (SCN-06). Core records an `ai.switch` audit event.
 */
export default function AdminPage() {
  const { t } = useTranslation();
  const { put } = useAuth();
  const status = useCoreGet<{ enabled: boolean }>("/v1/ai/status");
  const [override, setOverride] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const enabled = override ?? (status.state === "ready" ? status.data.enabled : null);

  async function toggle() {
    if (enabled === null || busy) return;
    setBusy(true);
    setFailed(false);
    try {
      const result = await put<{ enabled: boolean }>("/v1/admin/ai", { enabled: !enabled });
      setOverride(result.enabled);
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="desk-head">
        <h1>{t("admin.title")}</h1>
      </div>
      <div className="desk-body">
        <section className="panel" aria-labelledby="ai-switch-title">
          <h2 id="ai-switch-title">{t("admin.aiTitle")}</h2>
          <p className="muted">{t("admin.aiBody")}</p>
          {status.state === "loading" && <p className="muted">{t("common.loading")}</p>}
          {(status.state === "error" || failed) && <p role="alert">{t("errors.generic")}</p>}
          {enabled !== null && (
            <div className="switch">
              <button
                type="button"
                role="switch"
                aria-checked={enabled}
                aria-label={t("admin.aiTitle")}
                disabled={busy}
                onClick={toggle}
              />
              <strong className={enabled ? "" : "error"}>{enabled ? t("admin.aiOn") : t("admin.aiOff")}</strong>
            </div>
          )}
          <p className="small faint">{t("admin.aiAudit")}</p>
        </section>
        <section className="panel panel-quiet">
          <p>{t("admin.noLearnerData")}</p>
        </section>
      </div>
    </>
  );
}
