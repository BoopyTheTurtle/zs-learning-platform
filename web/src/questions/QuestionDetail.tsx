import { useCallback, useState } from "react";
import { useTranslation } from "react-i18next";
import PageViewer from "../knowledge/PageViewer";
import type { PageList } from "../knowledge/types";
import { useKnowledgeGet } from "../knowledge/useKnowledgeGet";
import { errorKey } from "./errors";
import QuestionEditor from "./QuestionEditor";
import QuestionExamples from "./QuestionExamples";
import type { QuestionPatch, QuestionProposal } from "./types";

export interface Actions {
  approve: (proposal: QuestionProposal) => Promise<void>;
  save: (proposal: QuestionProposal, patch: QuestionPatch) => Promise<void>;
  discard: (proposal: QuestionProposal) => Promise<void>;
}

interface Props {
  proposal: QuestionProposal;
  actions: Actions;
  /** An error left by a bulk approval on this item. */
  note?: string | null;
  /**
   * False for an author on the course page: no approve button, and the wording names the content
   * owner as the one who approves. The queue leaves it out.
   */
  canApprove?: boolean;
  /**
   * Whether to list the question's confirmed examples, which only a content owner may read
   * (PRN-08). The default follows `canApprove`: the queue is the owner's.
   */
  examples?: boolean;
}

/**
 * One draft question with its source page beside it (CNT-02, CNT-03): the question, its answers
 * or expected points, the explanation, who drafted it, and the owner's three decisions. The page
 * viewer opens on the cited page; the owner may leaf through the document to check the context.
 * Nothing here publishes except "approve", which calls the one approval operation (ADR-0015).
 * An instructor opens the same detail from the course page without that button: an author edits
 * and discards, and an edit of an approved question returns it to the drafts.
 */
export default function QuestionDetail({ proposal, actions, note, canApprove = true, examples = canApprove }: Props) {
  const { t } = useTranslation();
  const q = proposal.question;
  const [editing, setEditing] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [page, setPage] = useState(q.source.page);
  const pages = useKnowledgeGet<PageList>(`/v1/versions/${q.source.version_id}/pages`);
  const title = pages.state === "ready" ? pages.data.document_title : null;
  const generation = q.generation ?? proposal.generation;

  const run = useCallback(
    async (work: () => Promise<void>, done?: () => void, saving = false) => {
      setBusy(true);
      setError(null);
      try {
        await work();
        done?.();
      } catch (failure) {
        const key = errorKey(failure);
        // A refused save is not a refused approval; the message says which.
        setError(t(`questions.error.${saving && key === "invalid" ? "invalidSave" : key}`));
        setBusy(false);
      }
    },
    [t],
  );

  const shownError = error ?? note ?? null;

  return (
    <div className="qq-detail">
      <section className="panel qq-question" aria-label={t("questions.detail")}>
        <div className="qq-badges">
          {q.origin === "ai" && <span className="badge badge-warn">{t("questions.aiDrafted")}</span>}
          {q.origin === "human" && <span className="badge">{t("questions.humanDrafted")}</span>}
          {!canApprove && (
            <span className={q.status === "approved" ? "badge badge-ok" : "badge"}>
              {t(q.status === "approved" ? "questions.statusApproved" : "questions.statusDraft")}
            </span>
          )}
          <span className="badge">{t("questions.version", { n: q.version })}</span>
          <span className="badge">{t(`questions.type.${q.type}`)}</span>
          {q.level != null && <span className="badge">{t(`questions.level.${q.level}`)}</span>}
          {q.critical && <span className="badge badge-crit">{t("questions.critical")}</span>}
        </div>
        {generation && (
          <p className="faint small">
            {t("questions.generation", {
              model: generation.model,
              where: t(`questions.locality.${generation.locality}`),
            })}
          </p>
        )}

        {q.status === "approved" && <p className="notice warn">{t("questions.editApprovedWarning")}</p>}

        {editing ? (
          <QuestionEditor
            question={q}
            busy={busy}
            error={shownError}
            note={canApprove ? undefined : t("questions.edit.stillDraftAuthor")}
            onCancel={() => {
              setEditing(false);
              setError(null);
            }}
            onSave={(patch) =>
              void run(
                () => actions.save(proposal, patch),
                () => {
                  setEditing(false);
                  setSaved(true);
                  setBusy(false);
                },
                true,
              )
            }
          />
        ) : (
          <>
            <h2 className="qq-text">{q.text.lv}</h2>
            {q.type === "free_text" ? (
              <div>
                <h3 className="qq-sub">{t("questions.expectedPoints")}</h3>
                <ul className="qq-points">
                  {(q.expected_points ?? []).map((point, i) => (
                    <li key={i}>
                      {point.lv}
                      {(point.weight ?? 1) > 1 && (
                        <>
                          {" "}
                          <span className="badge">{t("questions.pointWeight", { weight: point.weight })}</span>
                        </>
                      )}
                    </li>
                  ))}
                </ul>
                <p className="muted small">{t("questions.graderIs", { grader: t(`questions.grader.${q.grader ?? "human"}`) })}</p>
                {examples && <QuestionExamples questionId={q.id} />}
              </div>
            ) : (
              <div>
                <h3 className="qq-sub">{t(q.type === "single" ? "questions.optionsSingle" : "questions.optionsMulti")}</h3>
                <ul className="qq-choices">
                  {(q.options ?? []).map((option) => (
                    <li key={option.id} className={option.correct ? "correct" : undefined}>
                      <span className="qq-mark" aria-hidden="true">
                        {option.correct ? "✓" : "·"}
                      </span>
                      <span>{option.text.lv}</span>
                      {option.correct && <span className="badge badge-ok">{t("questions.correct")}</span>}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <div>
              <h3 className="qq-sub">{t("questions.explanation")}</h3>
              <p>{q.explanation.lv}</p>
            </div>
            <p className="muted small qq-source">
              {t("questions.source", { title: title ?? t("common.loading"), page: q.source.page })}
              {page !== q.source.page && (
                <>
                  {" "}
                  <button type="button" className="btn btn-secondary btn-sm" onClick={() => setPage(q.source.page)}>
                    {t("questions.backToSource")}
                  </button>
                </>
              )}
            </p>
          </>
        )}

        {saved && !editing && (
          <p className="notice" role="status">
            {t(canApprove ? "questions.saved" : "questions.savedAuthor")}
          </p>
        )}
        {!editing && shownError && (
          <p role="alert" className="error">
            {shownError}
          </p>
        )}

        {!editing && (
          <div className="qq-actions">
            {canApprove && (
              <button
                type="button"
                className="btn btn-primary"
                disabled={busy}
                onClick={() => void run(() => actions.approve(proposal))}
              >
                {t("questions.approve")}
              </button>
            )}
            <button
              type="button"
              className="btn btn-secondary"
              disabled={busy}
              onClick={() => {
                setSaved(false);
                setConfirming(false);
                setEditing(true);
              }}
            >
              {t("questions.edit.open")}
            </button>
            {q.status === "approved" ? null : confirming ? (
              <span className="qq-confirm" role="group" aria-label={t("questions.discardConfirm")}>
                <span>{t("questions.discardConfirm")}</span>
                <button type="button" className="btn btn-danger btn-sm" disabled={busy} onClick={() => void run(() => actions.discard(proposal))}>
                  {t("questions.discardYes")}
                </button>
                <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => setConfirming(false)}>
                  {t("questions.discardNo")}
                </button>
              </span>
            ) : (
              <button type="button" className="btn btn-danger" disabled={busy} onClick={() => setConfirming(true)}>
                {t("questions.discard")}
              </button>
            )}
          </div>
        )}
        <p className="faint small">{t(canApprove ? "questions.approveNote" : "questions.authorNote")}</p>
      </section>

      <div className="qq-page">
        <PageViewer versionId={q.source.version_id} page={page} onPageChange={setPage} />
      </div>
    </div>
  );
}
