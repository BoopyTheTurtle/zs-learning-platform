import { useState } from "react";
import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { useAuth } from "../auth/AuthContext";
import type { Course } from "../courses/types";
import { coreDetail, errorKey } from "./logic";

interface Props {
  onCreated: (course: Course) => void;
  onCancel: () => void;
}

/**
 * The new course form (CNT-01): POST /v1/courses, instructors only. A course starts as a draft with
 * no groups and no modules; the detail page adds both. A failure keeps what the instructor typed.
 */
export default function NewCourseForm({ onCreated, onCancel }: Props) {
  const { t } = useTranslation();
  const { post } = useAuth();
  const [titleLv, setTitleLv] = useState("");
  const [titleEn, setTitleEn] = useState("");
  const [description, setDescription] = useState("");
  const [safetyCritical, setSafetyCritical] = useState(false);
  const [busy, setBusy] = useState(false);
  const [missing, setMissing] = useState(false);
  const [failure, setFailure] = useState<unknown>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setFailure(null);
    setMissing(!titleLv.trim());
    if (!titleLv.trim()) return;
    setBusy(true);
    try {
      const body = {
        title: { lv: titleLv.trim(), en: titleEn.trim() },
        ...(description.trim() ? { description: { lv: description.trim(), en: "" } } : {}),
        safety_critical: safetyCritical,
        group_ids: [],
      };
      onCreated(await post<Course>("/v1/courses", body));
    } catch (error) {
      setFailure(error);
      setBusy(false);
    }
  }

  return (
    <section className="panel" aria-labelledby="ca-new-course">
      <h2 id="ca-new-course">{t("courseAdmin.create.heading")}</h2>
      <p className="muted small">{t("courseAdmin.create.intro")}</p>
      <form className="upload ca-form" onSubmit={(event) => void submit(event)} noValidate>
        <label>
          <span>{t("courseAdmin.create.titleLv")}</span>
          <input type="text" maxLength={200} required value={titleLv} onChange={(e) => setTitleLv(e.target.value)} />
        </label>
        <label>
          <span>{t("courseAdmin.create.titleEn")}</span>
          <input type="text" maxLength={200} value={titleEn} onChange={(e) => setTitleEn(e.target.value)} />
        </label>
        <label>
          <span>{t("courseAdmin.create.description")}</span>
          <textarea maxLength={1000} value={description} onChange={(e) => setDescription(e.target.value)} />
        </label>
        <div>
          <label className="qq-check">
            <input type="checkbox" checked={safetyCritical} onChange={(e) => setSafetyCritical(e.target.checked)} />
            <span>{t("courseAdmin.create.safetyCritical")}</span>
          </label>
          <p className="muted small">{t("courseAdmin.create.safetyCriticalHelp")}</p>
        </div>
        <div className="ca-actions">
          <button type="submit" className="btn btn-primary" disabled={busy}>
            {busy ? t("courseAdmin.create.creating") : t("courseAdmin.create.submit")}
          </button>
          <button type="button" className="btn btn-secondary" disabled={busy} onClick={onCancel}>
            {t("courseAdmin.create.cancel")}
          </button>
        </div>
        {missing && (
          <p role="alert" className="error">
            {t("courseAdmin.create.titleRequired")}
          </p>
        )}
        {failure !== null && (
          <p role="alert" className="error">
            {t(`courseAdmin.error.${errorKey(failure)}`)}
            {coreDetail(failure) && <span className="faint small"> ({coreDetail(failure)})</span>}
          </p>
        )}
      </form>
    </section>
  );
}
