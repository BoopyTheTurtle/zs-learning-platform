import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import type { Module } from "../courses/types";
import type { Doc } from "../knowledge/types";
import { coreDetail, errorKey, linkable, OUTCOMES_MAX, pageRange } from "./logic";

interface Props {
  courseId: string;
  /** A document to offer first: the one the instructor just uploaded. Opens the form at once. */
  documentId: string | null;
  onAdded: (module: Module) => void;
}

/**
 * The add-module picker (CNT-01, ADR-0015): one module links one published document. It lists the
 * documents the caller may see (GET /v1/documents of the document service) and calls
 * POST /v1/courses/{id}/modules; core resolves the document's current version and checks it again.
 */
export default function AddModulePanel({ courseId, documentId, onAdded }: Props) {
  const { t } = useTranslation();
  const { post, knowledge } = useAuth();
  const [open, setOpen] = useState(documentId !== null);
  const [docs, setDocs] = useState<Doc[] | null | "failed">(null);
  const [chosen, setChosen] = useState(documentId ?? "");
  const [titleLv, setTitleLv] = useState("");
  const [titleEn, setTitleEn] = useState("");
  const [outcomes, setOutcomes] = useState("");
  const [firstPage, setFirstPage] = useState("");
  const [lastPage, setLastPage] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<"document" | "title" | "pages" | null>(null);
  const [failure, setFailure] = useState<unknown>(null);
  const [added, setAdded] = useState(false);

  const load = useCallback(() => {
    setDocs(null);
    knowledge<Doc[]>("/v1/documents")
      .then((list) => {
        const usable = list.filter(linkable).sort((a, b) => a.title.localeCompare(b.title));
        setDocs(usable);
        // The uploaded document arrives chosen, with its title offered as the module's.
        const wanted = usable.find((d) => d.id === documentId);
        if (wanted) setTitleLv((current) => current || wanted.title);
        else if (documentId) setChosen("");
      })
      .catch(() => setDocs("failed"));
  }, [knowledge, documentId]);

  useEffect(() => {
    if (open) load();
  }, [open, load]);

  function choose(id: string) {
    const before = Array.isArray(docs) ? docs.find((d) => d.id === chosen) : undefined;
    const next = Array.isArray(docs) ? docs.find((d) => d.id === id) : undefined;
    setChosen(id);
    // Follow the document's title until the instructor writes their own.
    if (next && (!titleLv.trim() || titleLv === before?.title)) setTitleLv(next.title);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setFailure(null);
    setAdded(false);
    const range = pageRange(firstPage, lastPage);
    const wrong = !chosen ? "document" : !titleLv.trim() ? "title" : range === "bad" ? "pages" : null;
    setProblem(wrong);
    if (wrong) return;
    setBusy(true);
    try {
      const module = await post<Module>(`/v1/courses/${courseId}/modules`, {
        title: { lv: titleLv.trim(), en: titleEn.trim() },
        ...(outcomes.trim() ? { outcomes: outcomes.trim() } : {}),
        document_id: chosen,
        ...(range && range !== "bad" ? range : {}),
      });
      setChosen("");
      setTitleLv("");
      setTitleEn("");
      setOutcomes("");
      setFirstPage("");
      setLastPage("");
      setAdded(true);
      setOpen(false);
      onAdded(module);
    } catch (error) {
      setFailure(error);
    } finally {
      setBusy(false);
    }
  }

  if (!open) {
    return (
      <div className="ca-actions">
        <button type="button" className="btn btn-primary btn-sm" onClick={() => setOpen(true)}>
          {t("courseAdmin.addModule.open")}
        </button>
        {added && (
          <span className="notice" role="status">
            {t("courseAdmin.addModule.added")}
          </span>
        )}
      </div>
    );
  }

  return (
    <section className="panel" aria-labelledby="ca-add-module">
      <h3 id="ca-add-module">{t("courseAdmin.addModule.heading")}</h3>
      <p className="muted small">{t("courseAdmin.addModule.intro")}</p>
      {docs === null && <p className="muted">{t("common.loading")}</p>}
      {docs === "failed" && (
        <div className="ca-actions">
          <p role="alert" className="error">
            {t("courseAdmin.addModule.loadError")}
          </p>
          <button type="button" className="btn btn-secondary btn-sm" onClick={load}>
            {t("courseAdmin.addModule.retry")}
          </button>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => setOpen(false)}>
            {t("courseAdmin.addModule.cancel")}
          </button>
        </div>
      )}
      {Array.isArray(docs) && docs.length === 0 && (
        <div className="ca-actions">
          <p className="notice warn">{t("courseAdmin.addModule.noDocuments")}</p>
          <Link className="btn btn-primary btn-sm" to="/documents/upload">
            {t("courseAdmin.addModule.uploadLink")}
          </Link>
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => setOpen(false)}>
            {t("courseAdmin.addModule.cancel")}
          </button>
        </div>
      )}
      {Array.isArray(docs) && docs.length > 0 && (
        <form className="upload ca-form" aria-labelledby="ca-add-module" onSubmit={(event) => void submit(event)} noValidate>
          {documentId && !docs.some((d) => d.id === documentId) && <p className="notice warn">{t("courseAdmin.addModule.missing")}</p>}
          <label>
            <span>{t("courseAdmin.addModule.document")}</span>
            <select value={chosen} required onChange={(e) => choose(e.target.value)}>
              <option value="" disabled>
                {t("courseAdmin.addModule.choose")}
              </option>
              {docs.map((d) => (
                <option key={d.id} value={d.id}>
                  {t("courseAdmin.addModule.option", { title: d.title, version: d.latest_version.version_number })}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>{t("courseAdmin.modules.titleLv")}</span>
            <input type="text" maxLength={200} required value={titleLv} onChange={(e) => setTitleLv(e.target.value)} />
          </label>
          <label>
            <span>{t("courseAdmin.modules.titleEn")}</span>
            <input type="text" maxLength={200} value={titleEn} onChange={(e) => setTitleEn(e.target.value)} />
          </label>
          <label>
            <span>{t("courseAdmin.modules.outcomesField")}</span>
            <textarea maxLength={OUTCOMES_MAX} value={outcomes} onChange={(e) => setOutcomes(e.target.value)} />
            <small className="muted">{t("courseAdmin.modules.outcomesHelp")}</small>
            <small className="muted ca-count">{t("courseAdmin.modules.outcomesCount", { count: outcomes.length })}</small>
          </label>
          <fieldset className="ca-pages">
            <legend>{t("courseAdmin.pages.legend")}</legend>
            <label>
              <span>{t("courseAdmin.pages.first")}</span>
              <input type="number" min={1} value={firstPage} onChange={(e) => setFirstPage(e.target.value)} />
            </label>
            <label>
              <span>{t("courseAdmin.pages.last")}</span>
              <input type="number" min={1} value={lastPage} onChange={(e) => setLastPage(e.target.value)} />
            </label>
            <small className="muted">{t("courseAdmin.pages.help")}</small>
          </fieldset>
          <div className="ca-actions">
            <button type="submit" className="btn btn-primary" disabled={busy}>
              {busy ? t("courseAdmin.addModule.adding") : t("courseAdmin.addModule.submit")}
            </button>
            <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => setOpen(false)}>
              {t("courseAdmin.addModule.cancel")}
            </button>
          </div>
          {problem && (
            <p role="alert" className="error">
              {t(problem === "document" ? "courseAdmin.addModule.documentRequired" : problem === "pages" ? "courseAdmin.pages.invalid" : "courseAdmin.modules.titleRequired")}
            </p>
          )}
          {failure !== null && (
            <p role="alert" className="error">
              {t(`courseAdmin.error.${errorKey(failure)}`)}
              {coreDetail(failure) && <span className="faint small"> ({coreDetail(failure)})</span>}
            </p>
          )}
        </form>
      )}
    </section>
  );
}
