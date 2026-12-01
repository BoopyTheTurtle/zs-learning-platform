import { useCallback, useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import PageViewer from "../knowledge/PageViewer";
import ReportProblem from "../reports/ReportProblem";
import { REVIEW_NOTE_MAX } from "../reviews/types";
import AskAboutAnswer from "../tutor/AskAboutAnswer";
import "../reviews.css";
import type { GradedAnswer, PointJudgement, TestQuestion, TestResult } from "./types";

interface Props {
  result: TestResult;
  questions: TestQuestion[];
  /** The module's document version; the source page of every answer is a page of it. */
  versionId: string;
  /** A final test completes no module: its banner speaks of the test and the course (LRN-09, LRN-13). */
  /** Practice shows the answers alone: no score banner and no numbering (#225). */
  kind?: "module" | "final" | "practice";
}

/**
 * The feedback after submitting (LRN-06, LRN-11): the score, whether the module is complete, and
 * per question the learner's answer, the verdict, the correct answer, the approved explanation,
 * and a button that opens the source page in the page viewer. A free-text answer waits for an
 * evaluation; until then the score and completion are not final. Under every question the
 * learner may report the question itself to the content owner (LRN-15).
 */
export default function Feedback({ result, questions, versionId, kind = "module" }: Props) {
  const { t } = useTranslation();
  const final = kind === "final";
  const practice = kind === "practice";
  const heading = useRef<HTMLHeadingElement>(null);
  const [open, setOpen] = useState<{ answerId: string; version: string; page: number } | null>(null);
  const [asking, setAsking] = useState<string | null>(null);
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
      <section className={`quiz-banner ${tone}`} aria-labelledby="mt-result-title" hidden={practice}>
        <h2 id="mt-result-title" ref={heading} tabIndex={-1}>
          {waiting ? t("moduleTest.waitingTitle") : complete ? t(final ? "finalTest.completeTitle" : "moduleTest.completeTitle") : t("moduleTest.notYetTitle")}
        </h2>
        {waiting ? (
          <>
            <p>{t("moduleTest.waitingScore", { correct: choiceRight, total: choiceTotal })}</p>
            <p className="muted">{t(final ? "finalTest.waitingNote" : "moduleTest.waitingNote", { count: result.pending_answers })}</p>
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
        {!waiting && complete && <p>{t(final ? "finalTest.instructorConfirms" : "moduleTest.completeNote")}</p>}
        {!waiting && !complete && !stays && (
          <p className="muted">{t(final ? "finalTest.notYetNote" : "moduleTest.notYetNote", { mark: result.pass_mark_percent })}</p>
        )}
        {stays && <p className="muted">{t("moduleTest.staysNote")}</p>}
      </section>

      <ol className="quiz-feedback mt-feedback">
        {result.answers.map((answer, i) => {
          const question = questions.find((q) => q.id === answer.question_id);
          const isOpen = open?.answerId === answer.answer_id;
          // A partly right answer has credit and is not `correct` (LRN-14).
          const partly = typeof answer.score === "number" && answer.score > 0 && answer.score < 1;
          return (
            <li
              key={answer.answer_id}
              className={answer.correct === null || partly ? "waiting" : answer.correct ? "right" : "wrong"}
              data-question-id={answer.question_id}
            >
              {!practice && <p className="muted">{t("quiz.questionOf", { n: i + 1, total: result.answers.length })}</p>}
              <p className="quiz-text">{question?.text ?? answer.question_id}</p>
              <p className="mt-verdict">
                <strong>
                  {answer.correct === null
                    ? t("moduleTest.awaiting")
                    : partly
                      ? t("moduleTest.partly", { percent: Math.round((answer.score ?? 0) * 100) })
                      : answer.correct
                        ? t("quiz.right")
                        : t("quiz.wrong")}
                </strong>
              </p>
              {answer.assisted && (
                <p className="mt-note">
                  <span className="badge">{t("practice.assisted")}</span>
                </p>
              )}
              <Chosen label={t("moduleTest.yourAnswerIs")} answer={answer} question={question} />
              {answer.correct === false && answer.correct_option_ids && (
                <Chosen label={t("moduleTest.correctAnswerIs")} answer={answer} question={question} correct />
              )}
              {answer.correct === null && <p className="notice mt-note">{t(final ? "finalTest.awaitingNote" : "moduleTest.awaitingNote")}</p>}
              {answer.grade?.evaluated_by === "ai" && (
                <>
                  <p className="notice mt-note">
                    <span className="badge">{t("moduleTest.aiEvaluated")}</span> {answer.grade.reason}
                  </p>
                  <Points points={answer.grade.points} />
                  {answer.grade.quote && (
                    <figure className="mt-quote">
                      <figcaption className="muted small">
                        {t("moduleTest.quote", { page: answer.grade.source_page ?? answer.source.page })}
                      </figcaption>
                      <blockquote>{answer.grade.quote}</blockquote>
                    </figure>
                  )}
                  <ReviewRequest answer={answer} />
                </>
              )}
              {answer.grade?.evaluated_by === "human" && (
                <>
                  <p className="notice mt-note">
                    <span className="badge">{t("moduleTest.gradedByInstructor")}</span>{" "}
                    {answer.grade.comment ?? ""}
                  </p>
                  <Points points={answer.grade.points} />
                </>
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
                </button>{" "}
                {!practice && (
                  <>
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      aria-expanded={asking === answer.answer_id}
                      onClick={() => setAsking((id) => (id === answer.answer_id ? null : answer.answer_id))}
                    >
                      {t("tutor.title")}
                    </button>{" "}
                  </>
                )}
                <ReportProblem target={{ type: "question", questionId: answer.question_id }} />
              </p>
              {!practice && asking === answer.answer_id && <AskAboutAnswer answerId={answer.answer_id} />}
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

/**
 * The correction per expected point (LRN-14): each point as covered or missing, in words and not
 * by colour alone. Core sends the points with a result only, so this never shows before submit.
 */
export function Points({ points }: { points: PointJudgement[] | undefined }) {
  const { t } = useTranslation();
  if (!points || points.length === 0) return null;
  return (
    <div className="mt-points">
      <span className="muted">{t("moduleTest.points.title")}</span>
      <ul>
        {points.map((point, i) => (
          <li key={i} className={point.covered ? "covered" : "missing"}>
            <strong>{t(point.covered ? "moduleTest.points.covered" : "moduleTest.points.missing")}:</strong> {point.text}
          </li>
        ))}
      </ul>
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

/**
 * Under an AI-evaluated grade: the learner may ask a human to review it (LRN-14), with a short
 * note on what is wrong with the correction. The AI grade stays until an instructor of the
 * learner's group decides; the button shows once per grade.
 */
function ReviewRequest({ answer }: { answer: GradedAnswer }) {
  const { t } = useTranslation();
  const { post } = useAuth();
  const [asked, setAsked] = useState(answer.review.state === "requested");
  const [note, setNote] = useState("");
  const [sent, setSent] = useState<string | null>(answer.review.note ?? null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const noteId = useId();

  if (answer.review.state === "resolved") return null;
  if (asked) {
    return (
      <div className="mt-note">
        <p className="muted small mt-note">{t("moduleTest.reviewRequested")}</p>
        {sent && (
          <p className="small mt-note">
            <span className="muted">{t("moduleTest.yourNote")}</span> <q className="mt-free">{sent}</q>
          </p>
        )}
      </div>
    );
  }

  async function ask() {
    setBusy(true);
    setFailed(false);
    const words = note.trim();
    try {
      await post(`/v1/answers/${answer.answer_id}/review-requests`, words ? { note: words } : {});
      setSent(words || null);
      setAsked(true);
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 409) setAsked(true);
      else setFailed(true);
      setBusy(false);
    }
  }

  return (
    <div className="review-request mt-note">
      <label className="review-request-note" htmlFor={noteId}>
        <span className="muted small">{t("moduleTest.reviewNote", { max: REVIEW_NOTE_MAX })}</span>
        <textarea
          id={noteId}
          rows={2}
          maxLength={REVIEW_NOTE_MAX}
          disabled={busy}
          value={note}
          onChange={(event) => setNote(event.target.value)}
        />
      </label>
      <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={ask}>
        {t("moduleTest.requestReview")}
      </button>
      {failed && (
        <span role="alert" className="error small">
          {t("moduleTest.reviewError")}
        </span>
      )}
    </div>
  );
}
