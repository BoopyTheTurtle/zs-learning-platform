import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";

interface AuditEntry {
  seq: number;
  at: string;
  actor: string;
  action: string;
  target: string;
  detail: Record<string, unknown>;
  hash: string;
}

interface Verification {
  valid: boolean;
  entries: number;
  broken_at: number | null;
}

const PAGE = 100;

/** Entries carry coded values only. Model name and version get their own column when an entry has them. */
function detailText(detail: Record<string, unknown>): string {
  return Object.entries(detail)
    .filter(([key]) => key !== "model" && key !== "model_version")
    .map(([key, value]) => `${key}: ${typeof value === "object" ? JSON.stringify(value) : String(value)}`)
    .join(", ");
}

function modelText(detail: Record<string, unknown>): string {
  return [detail.model, detail.model_version]
    .filter((part) => part !== undefined && part !== null)
    .map(String)
    .join(" ");
}

/**
 * The audit log, newest first (SEC-25, NFR-09). Core serves it oldest first with an `after`
 * cursor, so the page asks the verification for the entry count and reads the last page.
 */
export default function AuditPage() {
  const { t, i18n } = useTranslation();
  const { get } = useAuth();
  const [entries, setEntries] = useState<AuditEntry[] | null>(null);
  const [verdict, setVerdict] = useState<Verification | null>(null);
  const [failed, setFailed] = useState(false);

  const load = useCallback(async () => {
    setFailed(false);
    try {
      const check = await get<Verification>("/v1/audit/verify");
      const page = await get<{ entries: AuditEntry[] }>(
        `/v1/audit?after=${Math.max(0, check.entries - PAGE)}&limit=${PAGE}`,
      );
      setVerdict(check);
      setEntries([...page.entries].reverse());
    } catch {
      setFailed(true);
    }
  }, [get]);

  useEffect(() => {
    void load();
  }, [load]);

  const showModel = !!entries?.some((entry) => modelText(entry.detail));

  return (
    <>
      <div className="desk-head">
        <h1>{t("audit.title")}</h1>
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => void load()}>
          {t("audit.refresh")}
        </button>
      </div>
      <div className="desk-body">
        <p className="muted small">{t("audit.intro")}</p>
        {verdict && (
          <p className={`notice${verdict.valid ? "" : " warn"}`} role="status">
            {verdict.valid ? t("audit.valid", { count: verdict.entries }) : t("audit.broken", { seq: verdict.broken_at })}
          </p>
        )}
        {failed && <p role="alert">{t("errors.generic")}</p>}
        {!entries && !failed && <p className="muted">{t("common.loading")}</p>}
        {entries && entries.length === 0 && <p className="muted">{t("audit.none")}</p>}
        {entries && entries.length > 0 && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>#</th>
                  <th>{t("audit.time")}</th>
                  <th>{t("audit.actor")}</th>
                  <th>{t("audit.action")}</th>
                  <th>{t("audit.target")}</th>
                  {showModel && <th>{t("audit.model")}</th>}
                  <th>{t("audit.detail")}</th>
                </tr>
              </thead>
              <tbody>
                {entries.map((entry) => (
                  <tr key={entry.seq}>
                    <td className="mono">{entry.seq}</td>
                    <td className="nowrap">{new Date(entry.at).toLocaleString(i18n.language)}</td>
                    <td className="mono">{entry.actor}</td>
                    <td className="mono">{entry.action}</td>
                    <td className="mono">{entry.target}</td>
                    {showModel && <td className="mono">{modelText(entry.detail) || "–"}</td>}
                    <td className="small">{detailText(entry.detail) || "–"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  );
}
