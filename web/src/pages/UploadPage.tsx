import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import UploadForm from "../knowledge/UploadForm";
import type { UploadResult } from "../knowledge/types";

/** Instructors and content owners upload a source document; it waits in review (DOC-01, DOC-04). */
export default function UploadPage() {
  const { t } = useTranslation();
  const [done, setDone] = useState<UploadResult | null>(null);
  return (
    <>
      <div className="desk-head">
        <h1>{t("upload.heading")}</h1>
      </div>
      <div className="desk-body">
        <p className="muted">{t("upload.intro")}</p>
        <UploadForm onDone={setDone} />
        {done && (
          <p role="status" className="notice">
            {t("upload.done", { title: done.document.title, version: done.version.version_number })}{" "}
            <Link className="link-button" to="/documents">
              {t("upload.toList")}
            </Link>
          </p>
        )}
      </div>
    </>
  );
}
