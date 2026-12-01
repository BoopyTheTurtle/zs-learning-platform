import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import CoverageNote from "../knowledge/CoverageNote";
import UploadForm from "../knowledge/UploadForm";
import type { UploadResult } from "../knowledge/types";

/**
 * Instructors and content owners upload a source document (DOC-01, DOC-04). A version that passes
 * the checks is published at once (ADR-0016), so the result leads an instructor straight on to a
 * course or a module from the new document (CNT-01).
 */
export default function UploadPage() {
  const { t } = useTranslation();
  const { hasRole } = useAuth();
  const [done, setDone] = useState<UploadResult | null>(null);
  const published = done !== null && (done.version.status === "published" || done.version.status === "approved");
  const onward = done ? new URLSearchParams({ document: done.document.id }) : null;
  return (
    <>
      <div className="desk-head">
        <h1>{t("upload.heading")}</h1>
      </div>
      <div className="desk-body">
        <p className="muted">{t("upload.intro")}</p>
        <UploadForm onDone={setDone} />
        {done && (
          <div role="status" className="notice">
            <p>
              {t(published ? "upload.donePublished" : "upload.done", { title: done.document.title, version: done.version.version_number })}{" "}
              <Link className="link-button" to="/documents">
                {t("upload.toList")}
              </Link>
            </p>
            <CoverageNote coverage={done.version.coverage} />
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
