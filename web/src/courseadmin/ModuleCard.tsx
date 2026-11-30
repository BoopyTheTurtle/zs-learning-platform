import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import type { Module } from "../courses/types";
import PageViewer from "../knowledge/PageViewer";
import type { Question } from "../questions/types";
import { localized } from "../ui/code";
import { coreDetail, countQuestions, errorKey } from "./logic";
import ModuleEditor from "./ModuleEditor";
import type { ModuleManage } from "./ModuleEditor";
import type { QuestionDraftResult } from "./types";

function excerpt(text: string): string {
  return text.length > 120 ? `${text.slice(0, 117)}…` : text;
}

interface Props {
  module: Module;
  /** The module's questions of both statuses; undefined while they load, null when they failed to load. */
  questions: Question[] | null | undefined;
  /** The content owner has the question queue; an instructor does not. */
  showQueueLink: boolean;
  /** Called after a drafting run, so the page reloads this module's questions. */
  onDrafted: (moduleId: string) => void;
  /** Set for an instructor on an unpublished course: edit, reorder, and remove (CNT-01). */
  manage?: ModuleManage;
}

/**
 * One module of a course for the content owner or an instructor: its deck, its question counts, the
 * human-triggered AI drafting (POST /v1/modules/{id}/question-drafts), and its questions. The AI
 * only files drafts; nothing here approves one.
 */
export default function ModuleCard({ module, questions, showQueueLink, onDrafted, manage }: Props) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "lv";
  const { post } = useAuth();
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<QuestionDraftResult | null>(null);
  const [failure, setFailure] = useState<unknown>(null);
  const [slides, setSlides] = useState(false);
  const [page, setPage] = useState(1);

  const counts = questions ? countQuestions(questions) : null;
  const rejected = result?.rejected.reduce((sum, r) => sum + r.count, 0) ?? 0;
  const headingId = `ca-module-${module.id}`;

  async function draft() {
    setBusy(true);
    setResult(null);
    setFailure(null);
    try {
      setResult(await post<QuestionDraftResult>(`/v1/modules/${module.id}/question-drafts`));
      onDrafted(module.id);
    } catch (error) {
      setFailure(error);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel ca-module" aria-labelledby={headingId}>
      <h3 id={headingId}>{t("courseAdmin.module", { n: module.position, title: localized(module.title, lang) })}</h3>

      <p className="ca-meta">
        <span>
          {t("courseAdmin.modules.deck")}:{" "}
          {module.page_count === null ? t("courseAdmin.modules.slidesUnknown") : t("courseAdmin.modules.slides", { count: module.page_count })}
        </span>
        <button type="button" className="btn btn-secondary btn-sm" aria-expanded={slides} onClick={() => setSlides((on) => !on)}>
          {slides ? t("courseAdmin.modules.hideSlides") : t("courseAdmin.modules.showSlides")}
        </button>
      </p>
      {slides && <PageViewer versionId={module.version_id} page={page} onPageChange={setPage} />}

      <div>
        <p className="muted small">{t("courseAdmin.modules.outcomes")}</p>
        {module.outcomes ? <p className="ca-outcomes">{module.outcomes}</p> : <p className="muted small">{t("courseAdmin.modules.noOutcomes")}</p>}
      </div>
      {manage && <ModuleEditor module={module} {...manage} />}

      <p className="ca-meta" aria-live="polite">
        {counts ? (
          <>
            <span className="badge">{t("courseAdmin.modules.draftCount", { count: counts.draft })}</span>
            <span className={counts.approved > 0 ? "badge badge-ok" : "badge badge-warn"}>
              {t("courseAdmin.modules.approvedCount", { count: counts.approved })}
            </span>
            {counts.approved === 0 && <span className="muted small">{t("courseAdmin.modules.noApproved")}</span>}
          </>
        ) : questions === null ? (
          <span className="error small">{t("courseAdmin.modules.countsError")}</span>
        ) : (
          <span className="muted small">{t("common.loading")}</span>
        )}
      </p>

      <div className="ca-actions">
        <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => void draft()}>
          {busy ? t("courseAdmin.modules.drafting") : t("courseAdmin.modules.draftQuestions")}
        </button>
        {showQueueLink && (
          <Link className="btn btn-secondary btn-sm" to={`/questions?course=${module.course_id}&module=${module.id}`}>
            {t("courseAdmin.modules.queue")}
          </Link>
        )}
      </div>
      {busy && <p className="muted small">{t("courseAdmin.modules.draftingHelp")}</p>}

      {result && (
        <div className="notice" role="status">
          <p>
            {t("courseAdmin.modules.saved", { count: result.proposals.length })}{" "}
            {rejected > 0 ? t("courseAdmin.modules.rejected", { count: rejected }) + ":" : t("courseAdmin.modules.rejectedNone")}
          </p>
          {rejected > 0 && (
            <ul className="ca-reasons">
              {result.rejected.map((r) => (
                <li key={r.code}>
                  {r.count} × {t(`courseAdmin.modules.reason.${r.code}`)}
                </li>
              ))}
            </ul>
          )}
          <p className="faint small">
            {t("courseAdmin.modules.model", { model: result.generation.model, provider: result.generation.provider })}
          </p>
        </div>
      )}
      {failure !== null && (
        <p role="alert" className="error">
          {t(`courseAdmin.error.${errorKey(failure)}`)}
          {coreDetail(failure) && <span className="faint small"> ({coreDetail(failure)})</span>}
        </p>
      )}

      {questions && (
        <details className="ca-questions">
          <summary>
            {t("courseAdmin.modules.questions")} ({questions.length})
          </summary>
          {questions.length === 0 ? (
            <p className="muted small">{t("courseAdmin.modules.noQuestions")}</p>
          ) : (
            <ul className="ca-qlist">
              {questions.map((q) => (
                <li key={q.id}>
                  <span>{excerpt(q.text.lv)}</span>
                  <span className="ca-meta">
                    <span className={q.status === "approved" ? "badge badge-ok" : "badge"}>{t(`courseAdmin.modules.qStatus.${q.status}`)}</span>
                    <span className={q.origin === "ai" ? "badge badge-warn" : "badge"}>{t(`courseAdmin.modules.origin.${q.origin}`)}</span>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </details>
      )}
    </section>
  );
}
