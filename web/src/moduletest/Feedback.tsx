import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import PageViewer from "../knowledge/PageViewer";
import type { GradedAnswer, TestQuestion, TestResult } from "./types";

interface Props {
  result: TestResult;
  questions: TestQuestion[];
  /** The module's document version; the source page of every answer is a page of it. */
  versionId: string;
}

/**
 * The feedback after submitting (LRN-06, LRN-11): the score, whether the module is complete, and
 * per question the learner's answer, the verdict, the correct answer, the approved explanation,
 * and a button that opens the source page in the page viewer. A free-text answer waits for an
 * evaluation; until then the score and completion are not final.
 */
export default function Feedback({ result, questions, versionId }: Props) {
  const { t } = useTranslation();
  const heading = useRef<HTMLHeadingElement>(null);
  const [open, setOpen] = useState<{ answerId: string; version: string; page: number } | null>(null);
  const opener = useRef<HTMLElement | null>(null);
  const waiting = result.status === "awaiting_review";
  const complete = result.passed === true;
  const stays = !complete && result.module_progress?.status === "completed";
  const choiceTotal = result.answers.filter((a) => a.type !== "free_text").length;
  const choiceRight = result.answers.filter((a) => a.type !== "free_text" && a.correct).length;

  useEffect(() => {
    heading.current?.focus();
  }, []);

  const change = useCallback((page: number) => setOpen((o) => o && { ...o, page }), []);
  const close = useCallback(() => {
    setOpen(null);
    window.setTimeout(() => opener.current?.focus(), 0);
  }, []);

  const tone = waiting ? "waiting" : complete ? "passed" : "failed";
  return (
    <div className="stack-lg">
      <section className={`quiz-banner ${tone}`} aria-labelledby="mt-result-title">
        <h2 id="mt-result-title" ref={heading} tabIndex={-1}>
          {waiting ? t("moduleTest.waitingTitle") : complete ? t("moduleTest.completeTitle") : t("moduleTest.notYetTitle")}
        </h2>
        {waiting ? (
          <>
            <p>{t("moduleTest.waitingScore", { correct: choiceRight, total: choiceTotal })}</p>
            <p className="muted">{t("moduleTest.waitingNote", { count: result.pending_answers })}</p>
          </>
        ) : (
          <p>
            {t("moduleTest.score", {
              percent: result.score_percent,
              correct: result.correct,
              total: result.total,
              mark: result.pass_mark_percent,
            })}
          </p>
        )}
        {!waiting && complete && <p>{t("moduleTest.completeNote")}</p>}
        {!waiting && !complete && !stays && (
          <p className="muted">{t("moduleTest.notYetNote", { mark: result.pass_mark_percent })}</p>
        )}
        {stays && <p className="muted">{t("moduleTest.staysNote")}</p>}
      </section>

      <ol className="quiz-feedback mt-feedback">
        {result.answers.map((answer, i) => {
          const question = questions.find((q) => q.id === answer.question_id);
          const isOpen = open?.answerId === answer.answer_id;
          return (
            <li
              key={answer.answer_id}
              className={answer.correct === null ? "waiting" : answer.correct ? "right" : "wrong"}
              data-question-id={answer.question_id}
            >
              <p className="muted">{t("quiz.questionOf", { n: i + 1, total: result.answers.length })}</p>
              <p className="quiz-text">{question?.text ?? answer.question_id}</p>
              <p className="mt-verdict">
                <strong>
                  {answer.correct === null
                    ? t("moduleTest.awaiting")
                    : answer.correct
                      ? t("quiz.right")
                      : t("quiz.wrong")}
                </strong>
              </p>
              <Chosen label={t("moduleTest.yourAnswerIs")} answer={answer} question={question} />
              {answer.correct === false && answer.correct_option_ids && (
                <Chosen label={t("moduleTest.correctAnswerIs")} answer={answer} question={question} correct />
              )}
              {answer.correct === null && <p className="notice mt-note">{t("moduleTest.awaitingNote")}</p>}
              {answer.grade?.evaluated_by === "ai" && (
                <p className="notice mt-note">
                  <span className="badge">{t("moduleTest.aiEvaluated")}</span> {answer.grade.reason}
                </p>
              )}
              {answer.explanation && (
                <p>
                  <span className="muted">{t("quiz.why")}: </span>
                  {answer.explanation}
                </p>
              )}
              <p>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  aria-expanded={isOpen}
                  onClick={(event) => {
                    if (isOpen) return close();
                    opener.current = event.currentTarget;
                    setOpen({ answerId: answer.answer_id, version: answer.source.version_id || versionId, page: answer.source.page });
                  }}
                >
                  {isOpen ? t("moduleTest.hideSource") : t("moduleTest.showSource", { page: answer.source.page })}
                </button>
              </p>
              {isOpen && open && (
                <PageViewer versionId={open.version} page={open.page} onPageChange={change} onClose={close} autoFocus />
              )}
            </li>
          );
        })}
      </ol>
    </div>
  );
}

/** The options the learner chose (or the correct ones), or the free text. */
function Chosen({
  label,
  answer,
  question,
  correct,
}: {
  label: string;
  answer: GradedAnswer;
  question: TestQuestion | undefined;
  correct?: boolean;
}) {
  const { t } = useTranslation();
  const ids = correct ? answer.correct_option_ids ?? [] : answer.answer.option_ids ?? [];
  const textOf = (id: string) => question?.options.find((o) => o.id === id)?.text ?? id;
  return (
    <div className={correct ? "mt-answer mt-correct" : "mt-answer"}>
      <span className="muted">{label}</span>
      {answer.type === "free_text" ? (
        <q className="mt-free">{answer.answer.text || t("moduleTest.noAnswer")}</q>
      ) : ids.length === 0 ? (
        <span>{t("moduleTest.noAnswer")}</span>
      ) : (
        <ul>
          {ids.map((id) => (
            <li key={id}>{textOf(id)}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
