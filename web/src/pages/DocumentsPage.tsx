import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import type { Group } from "../auth/types";
import { useCoreGet } from "../auth/useCoreGet";
import { DocumentAudience } from "../knowledge/Audience";
import CoverageNote from "../knowledge/CoverageNote";
import IngestionProgress from "../knowledge/IngestionProgress";
import UploadForm from "../knowledge/UploadForm";
import { useKnowledgeGet } from "../knowledge/useKnowledgeGet";
import type { Doc, DocVersion } from "../knowledge/types";
import { displayCode } from "../ui/code";

function formatSize(bytes: number): string {
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function Status({ status }: { status: DocVersion["status"] }) {
  const { t } = useTranslation();
  const tone = status === "approved" || status === "published" ? "badge-ok" : status === "revoked" || status === "withdrawn" ? "badge-crit" : "";
  return <span className={`badge ${tone}`}>{t(`documents.status.${status}`)}</span>;
}

/**
 * Withdraw a published version (DOC-07, DOC-08): POST /v1/versions/{id}/withdraw, for its uploader
 * or a content owner. The service removes the version from search in the same step and has the
 * last word on who may; its refusal shows here. The button asks first: a withdrawal cannot be undone.
 */
function WithdrawButton({ version, onWithdrawn }: { version: DocVersion; onWithdrawn: () => void }) {
  const { t } = useTranslation();
  const { knowledge } = useAuth();
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function withdraw() {
    setBusy(true);
    setError(null);
    try {
      await knowledge(`/v1/versions/${version.id}/withdraw`, { method: "POST" });
      setConfirming(false);
      onWithdrawn();
    } catch (failure) {
      const code = failure instanceof ApiError ? failure.body?.code : undefined;
      setError((code && t(`documents.curateErrors.${code}`, { defaultValue: "" })) || t("documents.curateErrors.generic"));
    } finally {
      setBusy(false);
    }
  }

  const failure = error && (
    <span role="alert" className="error small">
      {error}
    </span>
  );
  return confirming ? (
    <div className="doc-actions">
      <span className="small">{t("documents.withdrawConfirm")}</span>
      <button type="button" className="btn btn-danger btn-sm" disabled={busy} onClick={() => void withdraw()}>
        {busy ? t("documents.withdrawing") : t("documents.withdrawYes")}
      </button>
      <button
        type="button"
        className="btn btn-secondary btn-sm"
        disabled={busy}
        onClick={() => {
          setConfirming(false);
          setError(null);
        }}
      >
        {t("documents.withdrawNo")}
      </button>
      {failure}
    </div>
  ) : (
    <div className="doc-actions">
      <button type="button" className="btn btn-secondary btn-sm" onClick={() => setConfirming(true)}>
        {t("documents.withdraw")}
      </button>
      {failure}
    </div>
  );
}

/**
 * The document's safety-critical flag (ADR-0011, AST-03): PUT /v1/documents/{id}/safety-critical.
 * A content owner or an administrator changes any document, an instructor only one they uploaded;
 * everyone else sees the state. Turning it off asks first and says what that allows. Turning it
 * on is the safe direction and needs no question. The service has the last word on who may.
 */
function SafetySwitch({ doc, onChanged }: { doc: Doc; onChanged: () => void }) {
  const { t } = useTranslation();
  const { knowledge, hasRole, user } = useAuth();
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [changed, setChanged] = useState<boolean | null>(null);
  const critical = doc.safety_critical !== false;
  const mayChange = hasRole("content_owner", "admin") || (hasRole("instructor") && doc.created_by === user?.sub);
  const switchId = `safety-${doc.id}`;

  async function save(value: boolean) {
    setBusy(true);
    setError(null);
    setChanged(null);
    try {
      await knowledge(`/v1/documents/${doc.id}/safety-critical`, { method: "PUT", body: JSON.stringify({ safety_critical: value }) });
      setConfirming(false);
      setChanged(value);
      onChanged();
    } catch (failure) {
      const code = failure instanceof ApiError ? failure.body?.code : undefined;
      setError((code && t(`documents.safety.errors.${code}`, { defaultValue: "" })) || t("documents.safety.errors.generic"));
    } finally {
      setBusy(false);
    }
  }

  if (!mayChange) {
    return (
      <p className="small">
        <span className={`badge ${critical ? "badge-ok" : "badge-warn"}`}>{critical ? t("documents.safety.on") : t("documents.safety.off")}</span>
      </p>
    );
  }
  return (
    <div className="stack">
      <div className="doc-actions">
        <input
          id={switchId}
          type="checkbox"
          role="switch"
          checked={critical}
          disabled={busy}
          onChange={() => {
            setError(null);
            setChanged(null);
            if (critical) setConfirming(true);
            else void save(true);
          }}
        />
        <label htmlFor={switchId}>{t("documents.safety.switch")}</label>
        <span className="small muted">{critical ? t("documents.safety.onHint") : t("documents.safety.offHint")}</span>
      </div>
      {confirming && (
        <div className="doc-actions" role="group" aria-label={t("documents.safety.switch")}>
          <span className="small">{t("documents.safety.offConfirm")}</span>
          <button type="button" className="btn btn-danger btn-sm" disabled={busy} onClick={() => void save(false)}>
            {busy ? t("documents.safety.saving") : t("documents.safety.offYes")}
          </button>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            disabled={busy}
            onClick={() => {
              setConfirming(false);
              setError(null);
            }}
          >
            {t("documents.safety.offNo")}
          </button>
        </div>
      )}
      {error && (
        <span role="alert" className="error small">
          {error}
        </span>
      )}
      {changed !== null && (
        <p role="status" className="notice">
          {changed ? t("documents.safety.changedOn") : t("documents.safety.changedOff")}
        </p>
      )}
    </div>
  );
}

/** Every version of one document, newest first, each with its status (DOC-05). */
function Versions({ documentId, onChanged }: { documentId: string; onChanged: () => void }) {
  const { t, i18n } = useTranslation();
  const { hasRole, user } = useAuth();
  const [withdrawn, setWithdrawn] = useState<number | null>(null);
  const versions = useKnowledgeGet<DocVersion[]>(`/v1/documents/${documentId}/versions`);
  if (versions.state === "loading") return <p className="muted">{t("common.loading")}</p>;
  if (versions.state === "error") {
    return (
      <div className="doc-actions">
        <p role="alert" className="error">
          {t("documents.versionsError")}
        </p>
        <button type="button" className="btn btn-secondary btn-sm" onClick={versions.reload}>
          {t("documents.retry")}
        </button>
      </div>
    );
  }
  // A content owner curates every document; an instructor withdraws only what they uploaded.
  // A version still in the pipeline can be withdrawn too: its job stops and nothing is published (#254).
  const open = (v: DocVersion) => v.ingestion?.state === "queued" || v.ingestion?.state === "running" || v.ingestion?.state === "failed";
  const mayWithdraw = (v: DocVersion) => (v.status === "published" || open(v)) && (hasRole("content_owner") || v.created_by === user?.sub);
  const anyAction = versions.data.some(mayWithdraw);
  return (
    <>
      {withdrawn !== null && (
        <p role="status" className="notice">
          {t("documents.withdrawn", { version: withdrawn })}
        </p>
      )}
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>{t("documents.version")}</th>
              <th>{t("documents.statusLabel")}</th>
              <th>{t("documents.file")}</th>
              <th>{t("documents.chunks")}</th>
              <th>{t("documents.uploaded")}</th>
              <th>{t("documents.uploadedBy")}</th>
              {anyAction && <th>{t("documents.actions")}</th>}
            </tr>
          </thead>
          <tbody>
            {versions.data.map((v) => (
              <tr key={v.id}>
                <td className="mono">{v.version_number}</td>
                <td>
                  <Status status={v.status} />
                </td>
                <td>
                  {v.filename}{" "}
                  <span className="muted">
                    ({v.format.toUpperCase()}, {formatSize(v.size_bytes)})
                  </span>
                  {v.ingestion && v.ingestion.state !== "done" && v.ingestion.state !== "stopped" ? (
                    <IngestionProgress key={`${v.id}-${v.status}-${v.ingestion.state}`} version={v} onChange={(next) => next.ingestion?.state === "done" && onChanged()} />
                  ) : (
                    <CoverageNote coverage={v.coverage} />
                  )}
                </td>
                <td className="mono">{v.chunk_count}</td>
                <td className="nowrap">{new Date(v.created_at).toLocaleString(i18n.language)}</td>
                <td className="nowrap">{v.created_by === user?.sub ? t("documents.you") : <span className="mono">{displayCode(v.created_by)}</span>}</td>
                {anyAction && (
                  <td>
                    {mayWithdraw(v) && (
                      <WithdrawButton
                        version={v}
                        onWithdrawn={() => {
                          setWithdrawn(v.version_number);
                          versions.reload();
                          onChanged();
                        }}
                      />
                    )}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function DocumentCard({ doc, groups, onChanged }: { doc: Doc; groups: Group[] | null; onChanged: () => void }) {
  const { t } = useTranslation();
  const [showVersions, setShowVersions] = useState(false);
  const [adding, setAdding] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const [coverage, setCoverage] = useState<DocVersion["coverage"]>(null);

  return (
    <li className="panel">
      <div className="row-between wrap">
        <strong>{doc.title}</strong>
        <span className="row">
          <span className="badge">{t(`clearance.${doc.classification}`)}</span>
          <Status status={doc.latest_version.status} />
        </span>
      </div>
      <p className="muted small">{t("documents.summary", { count: doc.version_count, latest: doc.latest_version.version_number })}</p>
      <SafetySwitch doc={doc} onChanged={onChanged} />
      <DocumentAudience doc={doc} groups={groups} onChanged={onChanged} />
      <div className="doc-actions">
        <button type="button" className="btn btn-secondary btn-sm" aria-expanded={showVersions} onClick={() => setShowVersions(!showVersions)}>
          {showVersions ? t("documents.hideVersions") : t("documents.showVersions")}
        </button>
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => setAdding(!adding)}>
          {t("documents.newVersion")}
        </button>
      </div>
      {adding && (
        <UploadForm
          document={doc}
          onDone={(result) => {
            setAdding(false);
            setShowVersions(true);
            setRefresh((n) => n + 1);
            setMessage(t("upload.doneVersion", { version: result.version.version_number }));
            setCoverage(result.version.coverage);
            onChanged();
          }}
        />
      )}
      {message && (
        <div role="status" className="notice">
          <p>{message}</p>
          <CoverageNote coverage={coverage} />
        </div>
      )}
      {showVersions && <Versions key={refresh} documentId={doc.id} onChanged={onChanged} />}
    </li>
  );
}

/**
 * Documents the caller may see (classification at or below clearance, and an audience that admits
 * them), by title. A version is published when its upload passes the checks (ADR-0016); no review
 * step stands between. Each document lists its versions with their status (DOC-05), and a published
 * one can be withdrawn. Each shows its audience (DOC-06), with core's group labels.
 */
export default function DocumentsPage() {
  const { t } = useTranslation();
  const { hasRole } = useAuth();
  const docs = useKnowledgeGet<Doc[]>("/v1/documents");
  const groupList = useCoreGet<Group[]>("/v1/groups");
  const groups = groupList.state === "ready" ? groupList.data : groupList.state === "error" ? null : [];
  const sorted = docs.state === "ready" ? [...docs.data].sort((a, b) => a.title.localeCompare(b.title)) : [];
  return (
    <>
      <div className="desk-head">
        <h1>{t("documents.title")}</h1>
        {hasRole("instructor", "content_owner") && (
          <Link className="btn btn-secondary btn-sm" to="/documents/upload">
            {t("documents.upload")}
          </Link>
        )}
      </div>
      <div className="desk-body">
        <p className="muted small">{t("documents.notSearchable")}</p>
        {docs.state === "loading" && <p className="muted">{t("common.loading")}</p>}
        {docs.state === "error" && (
          <div className="doc-actions">
            <p role="alert" className="error">
              {t("documents.loadError")}
            </p>
            <button type="button" className="btn btn-secondary btn-sm" onClick={docs.reload}>
              {t("documents.retry")}
            </button>
          </div>
        )}
        {docs.state === "ready" && docs.data.length === 0 && <p className="muted">{t("documents.none")}</p>}
        {docs.state === "ready" && (
          <ul className="stack" style={{ listStyle: "none", margin: 0, padding: 0 }}>
            {sorted.map((doc) => (
              <DocumentCard key={doc.id} doc={doc} groups={groups} onChanged={docs.reload} />
            ))}
          </ul>
        )}
      </div>
    </>
  );
}
