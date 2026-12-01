import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router-dom";
import type { Module } from "../courses/types";
import PageViewer from "../knowledge/PageViewer";
import type { Question } from "../questions/types";
import { localized } from "../ui/code";
import { coreDetail, countQuestions, errorKey, jobErrorKey } from "./logic";
import ModuleEditor from "./ModuleEditor";
import type { ModuleManage } from "./ModuleEditor";
import ModuleQuestions from "./ModuleQuestions";
import ModuleTestSettings from "./ModuleTestSettings";
import SummaryPanel from "./SummaryPanel";
import NewQuestionForm from "./NewQuestionForm";
import DraftResult from "./DraftResult";
import DraftSteerForm from "./DraftSteerForm";
import type { QuestionDraftRequest } from "./types";
import { useDraftingJob } from "./useDraftingJob";

interface Props {
  module: Module;
  /** The module's questions of both statuses; undefined while they load, null when they failed to load. */
  questions: Question[] | null | undefined;
  /** The content owner has the question queue; an instructor does not. */
  showQueueLink: boolean;
  /** Called after a drafting run or a change to a question, so the page reloads this module's questions. */
  onDrafted: (moduleId: string) => void;
  /** Instructors and content owners write, edit, and discard questions; core lets both. */
  canAuthor?: boolean;
  /** Only an instructor sets a module test's pass mark and attempt limit. */
  canSetTest?: boolean;
  /** Set for an instructor on an unpublished course: edit, reorder, and remove (CNT-01). */
  manage?: ModuleManage;
}

/**
 * One module of a course for the content owner or an instructor: its deck, its question counts, the
 * human-triggered AI drafting (POST /v1/modules/{id}/question-drafts), its questions, a form for
 * a hand-written question, and the test's settings. The AI and the author only file drafts;
 * nothing here approves one.
 */
export default function ModuleCard({ module, questions, showQueueLink, onDrafted, manage, canAuthor = false, canSetTest = false }: Props) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "lv";
  const { job, busy, failure, start } = useDraftingJob(module.id, canAuthor, () => onDrafted(module.id));
  const [slides, setSlides] = useState(false);
  const ranged = module.first_page != null && module.last_page != null;
  const [page, setPage] = useState(module.first_page ?? 1);
  const [writing, setWriting] = useState(false);
  const [written, setWritten] = useState(false);

  const counts = questions ? countQuestions(questions) : null;
  const headingId = `ca-module-${module.id}`;

  const draft = (body?: QuestionDraftRequest) => void start(body);

  return (
    <section className="panel ca-module" aria-labelledby={headingId}>
      <h3 id={headingId}>{t("courseAdmin.module", { n: module.position, title: localized(module.title, lang) })}</h3>

      <p className="ca-meta">
        <span>
          {t("courseAdmin.modules.deck")}:{" "}
          {module.page_count === null ? t("courseAdmin.modules.slidesUnknown") : t("courseAdmin.modules.slides", { count: module.page_count })}
          {ranged && <> ({t("courseAdmin.modules.range", { first: module.first_page, last: module.last_page })})</>}
        </span>
        <button type="button" className="btn btn-secondary btn-sm" aria-expanded={slides} onClick={() => setSlides((on) => !on)}>
          {slides ? t("courseAdmin.modules.hideSlides") : t("courseAdmin.modules.showSlides")}
        </button>
      </p>
      {slides && <PageViewer versionId={module.version_id} page={page} onPageChange={setPage} firstPage={module.first_page} lastPage={module.last_page} />}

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
        {canAuthor && (
          <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => draft()}>
            {busy ? t("courseAdmin.modules.drafting") : t("courseAdmin.modules.draftQuestions")}
          </button>
        )}
        {canAuthor && !writing && (
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => {
              setWritten(false);
              setWriting(true);
            }}
          >
            {t("courseAdmin.questions.write")}
          </button>
        )}
        {showQueueLink && (
          <Link className="btn btn-secondary btn-sm" to={`/questions?course=${module.course_id}&module=${module.id}`}>
            {t("courseAdmin.modules.queue")}
          </Link>
        )}
      </div>
      {canAuthor && <DraftSteerForm busy={busy} pageCount={module.page_count} firstPage={module.first_page ?? null} lastPage={module.last_page ?? null} onDraft={draft} />}
      {busy && (
        <p className="muted small" role="status">
          {t("courseAdmin.modules.draftingHelp")}
          {job?.progress && job.progress.ranges_total > 1 && (
            <> {t("courseAdmin.modules.draftingProgress", { done: job.progress.ranges_done, total: job.progress.ranges_total })}</>
          )}
        </p>
      )}
      {writing && (
        <NewQuestionForm
          module={module}
          onCancel={() => setWriting(false)}
          onCreated={() => {
            setWriting(false);
            setWritten(true);
            onDrafted(module.id);
          }}
        />
      )}
      {written && (
        <p className="notice" role="status">
          {t("courseAdmin.questions.created")}
        </p>
      )}
      {canAuthor && <SummaryPanel module={module} canDecide={showQueueLink} />}
      {canSetTest && <ModuleTestSettings module={module} />}

      {job?.status === "done" && job.result && <DraftResult result={job.result} />}
      {job?.status === "failed" && job.error && (
        <p role="alert" className="error">
          {t(`courseAdmin.error.${jobErrorKey(job.error.code)}`)}
        </p>
      )}
      {failure !== null && (
        <p role="alert" className="error">
          {t(`courseAdmin.error.${errorKey(failure)}`)}
          {coreDetail(failure) && <span className="faint small"> ({coreDetail(failure)})</span>}
        </p>
      )}

      {questions && (
        <ModuleQuestions
          module={module}
          questions={questions}
          canAuthor={canAuthor}
          onChanged={onDrafted}
          onSeed={(question, direction) => draft({ count: 1, seed: { question_id: question.id, direction } })}
          seedBusy={busy}
        />
      )}
    </section>
  );
}
