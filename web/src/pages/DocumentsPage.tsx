import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import UploadForm from "../knowledge/UploadForm";
import { useKnowledgeGet } from "../knowledge/useKnowledgeGet";
import type { Doc, DocVersion } from "../knowledge/types";

function formatSize(bytes: number): string {
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function Status({ status }: { status: DocVersion["status"] }) {
  const { t } = useTranslation();
  return <span className={`tag status-${status}`}>{t(`documents.status.${status}`)}</span>;
}

/** Approve a version in review, or revoke an approved one; content owners and admins only (DOC-07, DOC-08). */
function CurateButtons({ version, onChanged }: { version: DocVersion; onChanged: () => void }) {
  const { t } = useTranslation();
  const { knowledge } = useAuth();
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(action: "approve" | "revoke") {
    setBusy(true);
    setError(null);
    try {
      await knowledge(`/v1/versions/${version.id}/${action}`, { method: "POST" });
      setConfirming(false);
      onChanged();
    } catch (failure) {
      const code = failure instanceof ApiError ? failure.body?.code : undefined;
      setError(code && t(`documents.curateErrors.${code}`, { defaultValue: "" }) || t("errors.generic"));
    } finally {
      setBusy(false);
    }
  }

  if (version.status === "in_review") {
    return (
      <>
        <button type="button" disabled={busy} onClick={() => run("approve")}>
          {busy ? t("documents.approving") : t("documents.approve")}
        </button>
        {error && <span role="alert" className="error"> {error}</span>}
      </>
    );
  }
  if (version.status === "approved") {
    return confirming ? (
      <>
        <span>{t("documents.revokeConfirm")} </span>
        <button type="button" disabled={busy} onClick={() => run("revoke")}>
          {t("documents.revokeYes")}
        </button>{" "}
        <button type="button" disabled={busy} onClick={() => setConfirming(false)}>
          {t("documents.revokeNo")}
        </button>
        {error && <span role="alert" className="error"> {error}</span>}
      </>
    ) : (
      <button type="button" onClick={() => setConfirming(true)}>
        {t("documents.revoke")}
      </button>
    );
  }
  return null;
}

/** Every version of one document, newest first, each with its status (DOC-05). */
function Versions({ documentId, onChanged }: { documentId: string; onChanged: () => void }) {
  const { t, i18n } = useTranslation();
  const { hasRole } = useAuth();
  const canCurate = hasRole("content_owner", "admin");
  const versions = useKnowledgeGet<DocVersion[]>(`/v1/documents/${documentId}/versions`);
  if (versions.state === "loading") return <p className="muted">{t("common.loading")}</p>;
  if (versions.state === "error") return <p role="alert">{t("errors.generic")}</p>;
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>{t("documents.version")}</th>
            <th>{t("documents.statusLabel")}</th>
            <th>{t("documents.file")}</th>
            <th>{t("documents.chunks")}</th>
            <th>{t("documents.uploaded")}</th>
            {canCurate && <th>{t("documents.actions")}</th>}
          </tr>
        </thead>
        <tbody>
          {versions.data.map((v) => (
            <tr key={v.id}>
              <td>{v.version_number}</td>
              <td>
                <Status status={v.status} />
              </td>
              <td>
                {v.filename} <span className="muted">({v.format.toUpperCase()}, {formatSize(v.size_bytes)})</span>
              </td>
              <td>{v.chunk_count}</td>
              <td>{new Date(v.created_at).toLocaleString(i18n.language)}</td>
              {canCurate && (
                <td>
                  <CurateButtons
                    version={v}
                    onChanged={() => {
                      versions.reload();
                      onChanged();
                    }}
                  />
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function DocumentCard({ doc, onChanged }: { doc: Doc; onChanged: () => void }) {
  const { t } = useTranslation();
  const [showVersions, setShowVersions] = useState(false);
  const [adding, setAdding] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [message, setMessage] = useState<string | null>(null);

  return (
    <li>
      <div className="card-head">
        <strong>{doc.title}</strong>
        <span>
          <span className="tag">{t(`clearance.${doc.classification}`)}</span>{" "}
          <Status status={doc.latest_version.status} />
        </span>
      </div>
      <p className="muted">{t("documents.summary", { count: doc.version_count, latest: doc.latest_version.version_number })}</p>
      <div className="actions">
        <button type="button" onClick={() => setShowVersions(!showVersions)}>
          {showVersions ? t("documents.hideVersions") : t("documents.showVersions")}
        </button>
        <button type="button" onClick={() => setAdding(!adding)}>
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
            onChanged();
          }}
        />
      )}
      {message && <p role="status" className="notice">{message}</p>}
      {showVersions && <Versions key={refresh} documentId={doc.id} onChanged={onChanged} />}
    </li>
  );
}

/** Documents the caller may see (classification at or below clearance) with their newest status. */
export default function DocumentsPage() {
  const { t } = useTranslation();
  const { hasRole } = useAuth();
  const docs = useKnowledgeGet<Doc[]>("/v1/documents");
  return (
    <>
      <h1>{t("documents.title")}</h1>
      {hasRole("instructor", "content_owner") && (
        <p>
          <Link to="/documents/upload">{t("documents.upload")}</Link>
        </p>
      )}
      <p className="muted">{t("documents.notSearchable")}</p>
      {docs.state === "loading" && <p className="muted">{t("common.loading")}</p>}
      {docs.state === "error" && <p role="alert">{t("errors.generic")}</p>}
      {docs.state === "ready" && docs.data.length === 0 && <p className="muted">{t("documents.none")}</p>}
      {docs.state === "ready" && (
        <ul className="cards">
          {docs.data.map((doc) => (
            <DocumentCard key={doc.id} doc={doc} onChanged={docs.reload} />
          ))}
        </ul>
      )}
    </>
  );
}
