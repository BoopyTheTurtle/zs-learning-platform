import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import { INGESTION_STAGES, isProcessing } from "./types";
import type { DocVersion, IngestionStage } from "./types";

export const POLL_MS = 2000;

interface Props {
  /** The version as the upload (or a list) returned it. */
  version: DocVersion;
  /** Called with every newer copy of the version, so the page can react to publication. */
  onChange?: (version: DocVersion) => void;
  pollMs?: number;
}

/**
 * The stages of one version's background ingestion (#254, DOC-01, DOC-04): scanned, extracted,
 * rendered, indexed. While the job queues or runs, the component asks GET /v1/versions/{id} every
 * `pollMs`. A failed stage shows its reason and, when the service says a retry can cure it, a
 * button that queues the job again at that stage. The service has the last word on every state.
 */
export default function IngestionProgress({ version: first, onChange, pollMs = POLL_MS }: Props) {
  const { t } = useTranslation();
  const { knowledge } = useAuth();
  const [version, setVersion] = useState(first);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const changed = useRef(onChange);
  changed.current = onChange;

  const take = useCallback((next: DocVersion) => {
    setVersion(next);
    changed.current?.(next);
  }, []);

  const watching = isProcessing(version);
  useEffect(() => {
    if (!watching) return;
    let live = true;
    const timer = setTimeout(() => {
      knowledge<DocVersion>(`/v1/versions/${version.id}`)
        .then((next) => live && take(next))
        // A poll that fails once is not the end: the next tick asks again.
        .catch(() => live && setVersion((current) => ({ ...current })));
    }, pollMs);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [knowledge, version, watching, pollMs, take]);

  const ingestion = version.ingestion;
  if (!ingestion) return null;

  async function retry() {
    setBusy(true);
    setError(null);
    try {
      take(await knowledge<DocVersion>(`/v1/versions/${version.id}/ingestion/retry`, { method: "POST" }));
    } catch (caught) {
      const code = caught instanceof ApiError ? caught.body?.code : undefined;
      setError((code && t(`upload.stages.retryErrors.${code}`, { defaultValue: "" })) || t("upload.stages.retryErrors.generic"));
    } finally {
      setBusy(false);
    }
  }

  const byName = new Map<string, IngestionStage>(ingestion.stages.map((stage) => [stage.stage, stage]));
  const failed = ingestion.stages.find((stage) => stage.status === "failed");
  return (
    <div className="stack" aria-label={t("upload.stages.heading")}>
      <ol className="ingestion-stages">
        {INGESTION_STAGES.map((name) => {
          const stage = byName.get(name);
          const status = stage?.status ?? "pending";
          return (
            <li key={name} data-status={status}>
              <span className={`badge ${status === "done" ? "badge-ok" : status === "failed" ? "badge-crit" : ""}`}>{t(`upload.stages.${name}`)}</span>{" "}
              <span className="small muted">{t(`upload.stages.status.${status}`)}</span>
            </li>
          );
        })}
      </ol>
      {ingestion.state === "queued" && <p className="small muted">{t("upload.stages.queued")}</p>}
      {ingestion.state === "stopped" && <p className="small muted">{t("upload.stages.stopped")}</p>}
      {failed?.error && (
        <div role="alert" className="error small">
          <p>
            {t("upload.stages.failedAt", { stage: t(`upload.stages.${failed.stage}`) })}{" "}
            {t(`upload.errors.${failed.error.code}`, { defaultValue: "" }) || failed.error.message}
          </p>
          {ingestion.state === "failed" && !ingestion.retryable && <p>{t("upload.stages.anotherFile")}</p>}
          {ingestion.state === "failed" && ingestion.retryable && (
            <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => void retry()}>
              {busy ? t("upload.stages.retrying") : t("upload.stages.retry")}
            </button>
          )}
        </div>
      )}
      {error && (
        <p role="alert" className="error small">
          {error}
        </p>
      )}
    </div>
  );
}
