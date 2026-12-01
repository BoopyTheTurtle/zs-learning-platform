import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import CoverageNote from "../knowledge/CoverageNote";
import IngestionProgress from "../knowledge/IngestionProgress";
import UploadForm from "../knowledge/UploadForm";
import type { DocVersion, UploadResult } from "../knowledge/types";

/**
 * Instructors and content owners upload a source document (DOC-01, DOC-04). The upload returns at
 * once and the service processes the file in the background (#254): the page shows the stages and
 * follows them to the end. A version whose last stage succeeds is published (ADR-0016), and only
 * then does the result lead an instructor on to a course or a module from the new document
 * (CNT-01).
 */
export default function UploadPage() {
  const { t } = useTranslation();
  const { hasRole } = useAuth();
  const [done, setDone] = useState<UploadResult | null>(null);
  // The version as the stages last reported it; the upload's answer until the first poll.
  const [latest, setLatest] = useState<DocVersion | null>(null);
  const version = latest ?? done?.version ?? null;
  const published = version !== null && (version.status === "published" || version.status === "approved");
  const onward = done ? new URLSearchParams({ document: done.document.id }) : null;
  return (
    <>
      <div className="desk-head">
        <h1>{t("upload.heading")}</h1>
      </div>
      <div className="desk-body">
        <p className="muted">{t("upload.intro")}</p>
        <UploadForm
          onDone={(result) => {
            setLatest(null);
            setDone(result);
          }}
        />
        {done && (
          <div role="status" className="notice">
            <p>
              {t(published ? "upload.donePublished" : "upload.done", { title: done.document.title, version: done.version.version_number })}{" "}
              <Link className="link-button" to="/documents">
                {t("upload.toList")}
              </Link>
            </p>
            <IngestionProgress key={done.version.id} version={done.version} onChange={setLatest} />
            {published && <CoverageNote coverage={version.coverage} />}
            {published && hasRole("instructor") && (
              <>
                <p>{t("upload.next")}</p>
                <div className="doc-actions">
                  <Link className="btn btn-primary btn-sm" to={`/admin/courses?new=1&${onward}`}>
                    {t("upload.makeCourse")}
                  </Link>
                  <Link className="btn btn-secondary btn-sm" to={`/admin/courses?${onward}`}>
                    {t("upload.makeModule")}
                  </Link>
                </div>
              </>
            )}
          </div>
        )}
      </div>
    </>
  );
}
