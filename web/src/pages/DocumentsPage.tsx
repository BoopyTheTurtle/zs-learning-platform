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
  const tone =
    status === "approved" || status === "published"
      ? "badge-ok"
      : status === "in_review"
        ? "badge-warn"
        : status === "revoked" || status === "withdrawn"
          ? "badge-crit"
          : "";
  return <span className={`badge ${tone}`}>{t(`documents.status.${status}`)}</span>;
}

/** Approve a version in review, or revoke an approved one; content owners only (DOC-07, DOC-08). */
function CurateButtons({ version, onChanged }: { version: DocVersion; onChanged: () => void }) {
  const { t } = useTranslation();
  const { knowledge } = useAuth();
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(action: "revoke") {
    setBusy(true);
    setError(null);
    try {
      await knowledge(`/v1/versions/${version.id}/${action}`, { method: "POST" });
      setConfirming(false);
      onChanged();
    } catch (failure) {
      const code = failure instanceof ApiError ? failure.body?.code : undefined;
      setError((code && t(`documents.curateErrors.${code}`, { defaultValue: "" })) || t("errors.generic"));
    } finally {
      setBusy(false);
    }
  }

  const failure = error && (
    <span role="alert" className="error small">
      {error}
    </span>
  );
  if (version.status === "in_review") {
    // A curator reads the extracted text and the original before approving, so approval lives
    // on the review page and nowhere else.
    return <Link to={`/documents/review/${version.id}`}>{t("documents.openReview")}</Link>;
  }
  if (version.status === "approved") {
    return confirming ? (
      <div className="doc-actions">
        <span className="small">{t("documents.revokeConfirm")}</span>
        <button type="button" className="btn btn-danger btn-sm" disabled={busy} onClick={() => run("revoke")}>
          {t("documents.revokeYes")}
        </button>
        <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => setConfirming(false)}>
          {t("documents.revokeNo")}
        </button>
        {failure}
      </div>
    ) : (
      <div className="doc-actions">
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => setConfirming(true)}>
          {t("documents.revoke")}
        </button>
        {failure}
      </div>
    );
  }
  return null;
}

/** Every version of one document, newest first, each with its status (DOC-05). */
function Versions({ documentId, onChanged }: { documentId: string; onChanged: () => void }) {
  const { t, i18n } = useTranslation();
  const { hasRole } = useAuth();
  const canCurate = hasRole("content_owner");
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
              <td className="mono">{v.version_number}</td>
              <td>
                <Status status={v.status} />
              </td>
              <td>
                {v.filename}{" "}
                <span className="muted">
                  ({v.format.toUpperCase()}, {formatSize(v.size_bytes)})
                </span>
              </td>
              <td className="mono">{v.chunk_count}</td>
              <td className="nowrap">{new Date(v.created_at).toLocaleString(i18n.language)}</td>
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

function DocumentCard({ doc, onChanged, open }: { doc: Doc; onChanged: () => void; open: boolean }) {
  const { t } = useTranslation();
  const [showVersions, setShowVersions] = useState(open);
  const [adding, setAdding] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [message, setMessage] = useState<string | null>(null);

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
            onChanged();
          }}
        />
      )}
      {message && (
        <p role="status" className="notice">
          {message}
        </p>
      )}
      {showVersions && <Versions key={refresh} documentId={doc.id} onChanged={onChanged} />}
    </li>
  );
}

/** Documents the caller may see (classification at or below clearance); documents waiting for review come first. */
export default function DocumentsPage() {
  const { t } = useTranslation();
  const { hasRole } = useAuth();
  const docs = useKnowledgeGet<Doc[]>("/v1/documents");
  const sorted =
    docs.state === "ready"
      ? [...docs.data].sort(
          (a, b) =>
            Number(b.latest_version.status === "in_review") - Number(a.latest_version.status === "in_review") ||
            a.title.localeCompare(b.title),
        )
      : [];
  const waiting = sorted.filter((doc) => doc.latest_version.status === "in_review").length;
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
        {docs.state === "ready" && docs.data.length > 0 && (
          <p className="notice">{t("documents.waiting", { count: waiting })}</p>
        )}
        {docs.state === "loading" && <p className="muted">{t("common.loading")}</p>}
        {docs.state === "error" && <p role="alert">{t("errors.generic")}</p>}
        {docs.state === "ready" && docs.data.length === 0 && <p className="muted">{t("documents.none")}</p>}
        {docs.state === "ready" && (
          <ul className="stack" style={{ listStyle: "none", margin: 0, padding: 0 }}>
            {sorted.map((doc) => (
              <DocumentCard key={doc.id} doc={doc} onChanged={docs.reload} open={false} />
            ))}
          </ul>
        )}
      </div>
    </>
  );
}
