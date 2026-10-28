import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";
import ChunkList from "../knowledge/ChunkList";
import ReviewDecision from "../knowledge/ReviewDecision";
import { useKnowledgeGet } from "../knowledge/useKnowledgeGet";
import { useOriginal } from "../knowledge/useOriginal";
import type { VersionDetail } from "../knowledge/review";
import "../review.css";

function formatSize(bytes: number): string {
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** The original file: embedded when it is a PDF, always a download link as the fallback. */
function Original({ version }: { version: VersionDetail }) {
  const { t } = useTranslation();
  const original = useOriginal(version.id);
  return (
    <section aria-labelledby="original-heading">
      <h2 id="original-heading">{t("review.originalHeading")}</h2>
      {original.state === "loading" && <p className="muted">{t("common.loading")}</p>}
      {original.state === "error" && (
        <p role="alert" className="error">
          {t("review.originalError")}
        </p>
      )}
      {original.state === "ready" && (
        <>
          {version.format === "pdf" ? (
            <iframe className="review-pdf" src={original.url} title={version.filename} />
          ) : (
            <p className="muted">{t("review.noPreview", { format: version.format.toUpperCase() })}</p>
          )}
          <p>
            <a href={original.url} download={version.filename}>
              {t("review.download", { name: version.filename })}
            </a>
          </p>
        </>
      )}
    </section>
  );
}

/**
 * Read what you approve (DOC-05, PRN-11): the file's facts, the original, the extracted text
 * chunk by chunk, then the decision. Approval is not offered anywhere else.
 */
export default function ReviewPage() {
  const { t, i18n } = useTranslation();
  const { versionId = "" } = useParams();
  const detail = useKnowledgeGet<VersionDetail>(`/v1/versions/${versionId}`);

  if (detail.state === "loading") return <p className="muted">{t("common.loading")}</p>;
  if (detail.state === "error") {
    return (
      <>
        <p role="alert">{detail.status === 404 ? t("review.notFound") : t("errors.generic")}</p>
        <p>
          <Link to="/documents">{t("review.back")}</Link>
        </p>
      </>
    );
  }
  const v = detail.data;
  const uncovered = v.extraction.pages_uncovered ?? [];
  return (
    <>
      <p>
        <Link to="/documents">{t("review.back")}</Link>
      </p>
      <h1>{v.document_title}</h1>
      <p>
        <span className="tag">{t(`clearance.${v.classification}`)}</span>{" "}
        <span className={`tag status-${v.status}`}>{t(`documents.status.${v.status}`)}</span>{" "}
        <span className="muted">{t("review.versionNumber", { n: v.version_number })}</span>
      </p>

      <dl className="facts">
        <dt>{t("review.file")}</dt>
        <dd>
          {v.filename} ({v.format.toUpperCase()}, {formatSize(v.size_bytes)})
        </dd>
        <dt>{t("review.pageCount")}</dt>
        <dd>{v.page_count ?? "–"}</dd>
        <dt>{t("review.chunkCount")}</dt>
        <dd>{t("review.chunkSummary", { chunks: v.extraction.chunk_count, tokens: v.extraction.token_estimate })}</dd>
        <dt>{t("review.language")}</dt>
        <dd>{v.language}</dd>
        <dt>{t("review.scan")}</dt>
        <dd>{t("review.scanClean", { scanner: v.scan.scanner })}</dd>
        <dt>{t("review.uploadedBy")}</dt>
        <dd>
          <code>{v.created_by}</code>, {new Date(v.created_at).toLocaleString(i18n.language)}
        </dd>
      </dl>
      {uncovered.length > 0 && (
        <p role="note" className="notice review-warning">
          {t("review.uncovered", { count: uncovered.length, pages: uncovered.join(", ") })}
        </p>
      )}

      <ReviewDecision version={v} onChanged={detail.reload} />
      <div className="review-columns">
        <Original version={v} />
        <ChunkList versionId={v.id} />
      </div>
    </>
  );
}
