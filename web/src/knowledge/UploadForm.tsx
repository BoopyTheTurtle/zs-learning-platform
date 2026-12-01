import { useState } from "react";
import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";
import { ApiError } from "../auth/api";
import type { Clearance, Group } from "../auth/types";
import { useCoreGet } from "../auth/useCoreGet";
import { AudienceChoice } from "./Audience";
import { ACCEPTED_EXTENSIONS, CLASSIFICATIONS, uploadLimit } from "./types";
import type { Doc, UploadResult } from "./types";

interface Props {
  /** Set to add a version to this document; leave out to create a new document. */
  document?: Doc;
  onDone: (result: UploadResult) => void;
}

/**
 * One upload form for both cases. A new document needs a title and a classification (DOC-04),
 * and may name the groups it is for (DOC-06); a new version keeps the document's classification
 * and audience. The service checks everything again, and its error code picks the message here.
 */
export default function UploadForm({ document, onDone }: Props) {
  const { t } = useTranslation();
  const { knowledge, user } = useAuth();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [audience, setAudience] = useState<string[]>([]);
  const groupList = useCoreGet<Group[]>(document ? null : "/v1/groups");
  const groups = groupList.state === "ready" ? groupList.data : [];

  // A user cannot classify above their own clearance, so the list stops there.
  const limit = CLASSIFICATIONS.indexOf((user?.clearance ?? "public") as Clearance);
  const levels = CLASSIFICATIONS.filter((_, index) => index <= limit);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    const element = event.currentTarget;
    const form = new FormData(element);
    const file = form.get("file");
    if (!(file instanceof File) || file.size === 0) return setError(t("upload.errors.file_required"));
    if (file.size > uploadLimit(file.name)) return setError(t("upload.errors.file_too_large"));
    if (document) form.set("classification", document.classification);
    if (!form.get("classification")) return setError(t("upload.errors.classification_required"));
    if (!document && !String(form.get("title") ?? "").trim()) return setError(t("upload.errors.title_required"));
    if (!form.get("language")) form.delete("language");

    setBusy(true);
    try {
      const path = document ? `/v1/documents/${document.id}/versions` : "/v1/documents";
      const result = await knowledge<UploadResult>(path, { method: "POST", body: form });
      element.reset();
      setAudience([]);
      onDone(result);
    } catch (caught) {
      setError(messageFor(caught));
    } finally {
      setBusy(false);
    }
  }

  function messageFor(caught: unknown): string {
    if (caught instanceof ApiError) {
      const code = caught.body?.code;
      if (code && t(`upload.errors.${code}`, { defaultValue: "" })) return t(`upload.errors.${code}`);
      if (caught.status === 413) return t("upload.errors.file_too_large");
      if (caught.status === 403) return t("upload.errors.role_not_permitted");
    }
    return t("errors.generic");
  }

  return (
    <form className="upload" onSubmit={submit} noValidate>
      {!document && (
        <label>
          <span>{t("upload.title")}</span>
          <input name="title" type="text" maxLength={200} required />
        </label>
      )}
      <label>
        <span>{t("upload.file")}</span>
        <input name="file" type="file" accept={ACCEPTED_EXTENSIONS} required />
        <small className="muted">{t("upload.fileHint")}</small>
      </label>
      {document ? (
        <p className="muted">
          {t("upload.classification")}: {t(`clearance.${document.classification}`)}
        </p>
      ) : (
        <label>
          <span>{t("upload.classification")}</span>
          <select name="classification" defaultValue="" required>
            <option value="" disabled>
              {t("upload.chooseClassification")}
            </option>
            {levels.map((level) => (
              <option key={level} value={level}>
                {t(`clearance.${level}`)}
              </option>
            ))}
          </select>
        </label>
      )}
      {!document && <AudienceChoice groups={groups} chosen={audience} onChange={setAudience} disabled={busy} name="audience" />}
      <label>
        <span>{t("upload.language")}</span>
        <select name="language" defaultValue="">
          <option value="">{t("upload.languageAuto")}</option>
          <option value="lv">{t("language.lv")}</option>
          <option value="en">{t("language.en")}</option>
        </select>
      </label>
      <button type="submit" className="btn btn-primary" disabled={busy}>
        {busy ? t("upload.sending") : document ? t("upload.submitVersion") : t("upload.submit")}
      </button>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
    </form>
  );
}
