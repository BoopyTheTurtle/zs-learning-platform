import { FormEvent, useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import Feedback from "../moduletest/Feedback";
import HintSteps from "../moduletest/HintSteps";
import LevelPicker from "../moduletest/LevelPicker";
import QuestionField from "../moduletest/QuestionField";
import { isAnswered } from "../moduletest/types";
import type { Entry, GradedAnswer, PracticeFeedback, TestAttempt, TestResult } from "../moduletest/types";
import Icon from "../ui/Icon";
import { ArrowBox } from "../ui/marks";
import "../search.css";
import "../moduletest.css";

type Problem = "missing" | "forbidden" | "error";

function problemOf(error: unknown): Problem {
  if (error instanceof ApiError && error.status === 404) return "missing";
  if (error instanceof ApiError && error.status === 403) return "forbidden";
  return "error";
}

/** A result that holds one answer, so `Feedback` shows it in the shape of a test's feedback. */
function single(attempt: TestAttempt, answer: GradedAnswer): TestResult {
  return {
    attempt_id: attempt.id,
    number: attempt.number,
    status: "final",
    total: 1,
    correct: answer.correct ? 1 : 0,
    score_percent: null,
    pass_mark_percent: null,
    passed: null,
    pending_answers: answer.correct === null ? 1 : 0,
    answers: [answer],
  };
}

/**
 * Practice outside graded tests (LRN-01, LRN-04, #225): one module or one whole course. A rule on
 * the server draws the questions; the page asks one at a time, says why the rule chose it, and
 * shows the feedback at once. Nothing here changes a score, a pass state, or progress (LRN-09),
 * and the page says so. The learner may end the session before its last question.
 */
export default function PracticePage() {
  const { t, i18n } = useTranslation();
  const { moduleId, courseId } = useParams();
  const { get, post } = useAuth();
  const lang = i18n.language === "en" ? "en" : "lv";
  const [attempt, setAttempt] = useState<TestAttempt | null>(null);
  const [entry, setEntry] = useState<Entry | undefined>(undefined);
  const [feedback, setFeedback] = useState<PracticeFeedback | null>(null);
  const [result, setResult] = useState<TestResult | null>(null);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  const startPath = moduleId
    ? `/v1/modules/${encodeURIComponent(moduleId)}/practice-attempts`
    : `/v1/courses/${encodeURIComponent(courseId ?? "")}/practice-attempts`;

  // Start a session, or pick up the open one. Safe to run twice.
  const start = useCallback(
    async (language: string) => {
      const next = await post<TestAttempt>(`${startPath}?lang=${language}`);
      setAttempt(next);
      setFeedback(null);
      setResult(next.result ?? null);
      setEntry(undefined);
      window.scrollTo({ top: 0 });
    },
    [post, startPath],
  );

  useEffect(() => {
    let live = true;
    setProblem(null);
    setAttempt(null);
    start(lang).catch((error: unknown) => live && setProblem(problemOf(error)));
    return () => {
      live = false;
    };
    // A language switch must not start another session; the effect below reloads the open one.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [start]);

  const reload = useCallback(
    async (id: string) => {
      const next = await get<TestAttempt>(`/v1/test-attempts/${id}?lang=${lang}`);
      setAttempt(next);
      if (next.result) setResult(next.result);
      return next;
    },
    [get, lang],
  );

  // A language switch fetches the same attempt again so the question changes language.
  const attemptId = attempt?.id;
  useEffect(() => {
    if (!attemptId) return;
    reload(attemptId).catch(() => undefined);
  }, [attemptId, reload]);

  const answeredIds = new Set((attempt?.practice_answers ?? []).map((a) => a.question_id));
  if (feedback) answeredIds.delete(feedback.answer.question_id); // still on screen with its feedback
  const index = attempt ? attempt.questions.findIndex((q) => !answeredIds.has(q.id)) : -1;
  const question = attempt && index >= 0 ? attempt.questions[index] : null;

  async function check(event: FormEvent) {
    event.preventDefault();
    if (!attempt || !question || !isAnswered(entry) || busy) return;
    setBusy(true);
    setFailed(false);
    try {
      setFeedback(
        await post<PracticeFeedback>(`/v1/test-attempts/${attempt.id}/answers?lang=${lang}`, { question_id: question.id, ...entry }),
      );
    } catch {
      setFailed(true);
    }
    setBusy(false);
  }

  /** On to the next question; after the last one the server has closed the session. */
  async function next() {
    if (!attempt || busy) return;
    setBusy(true);
    setFailed(false);
    try {
      await reload(attempt.id);
      setFeedback(null);
      setEntry(undefined);
    } catch {
      setFailed(true);
    }
    setBusy(false);
  }

  async function end() {
    if (!attempt || busy) return;
    setBusy(true);
    setFailed(false);
    try {
      setResult(await post<TestResult>(`/v1/test-attempts/${attempt.id}/submit?lang=${lang}`, { answers: [] }));
      setFeedback(null);
    } catch {
      setFailed(true);
    }
    setBusy(false);
  }

  async function again() {
    if (busy) return;
    setBusy(true);
    setFailed(false);
    try {
      await start(lang);
    } catch {
      setFailed(true);
    }
    setBusy(false);
  }

  const back = attempt?.course_id ? `/courses/${attempt.course_id}` : courseId ? `/courses/${courseId}` : "/courses";
  const last = feedback?.state === "submitted";
  const done = result !== null && !feedback;
  return (
    <div className="quiz module-test practice">
      <Link className="back" to={back}>
        <Icon name="back" size={18} />
        {t("moduleTest.back")}
      </Link>
      <h1>{t("practice.title")}</h1>
      <p className="muted">{t("practice.safe")}</p>

      {problem && (
        <p role="alert" className="notice warn">
          {t(`practice.problem.${problem}`)}
        </p>
      )}
      {!problem && !attempt && <p className="muted">{t("practice.starting")}</p>}
      {attempt?.course_id && <LevelPicker courseId={attempt.course_id} refreshKey={(attempt.practice_answers ?? []).length + (feedback ? 1 : 0)} />}

      {attempt && question && !done && (
        <form onSubmit={check} lang={lang} className="stack-lg">
          {question.reason && (
            <p className="notice mt-note practice-reason">
              {t(`practice.reason.${question.reason}`)} <span className="badge">{t("practice.level", { level: question.level ?? 1 })}</span>
            </p>
          )}
          <QuestionField
            question={question}
            index={index}
            total={attempt.questions.length}
            entry={entry}
            disabled={busy || feedback !== null}
            onChange={setEntry}
          />
          {!feedback && (
            <button type="submit" className="btn btn-primary btn-block" disabled={!isAnswered(entry) || busy}>
              <span>{busy ? t("quiz.submitting") : t("practice.check")}</span>
              <ArrowBox />
            </button>
          )}
        </form>
      )}

      {attempt && question && !done && !feedback && (
        <HintSteps key={question.id} attemptId={attempt.id} question={question} lang={lang} disabled={busy} />
      )}

      {attempt && feedback && (
        <div lang={lang} className="stack-lg">
          <Feedback result={single(attempt, feedback.answer)} questions={attempt.questions} versionId={feedback.answer.source.version_id} kind="practice" />
          <button type="button" className="btn btn-primary btn-block" disabled={busy} onClick={() => void next()}>
            <span>{last ? t("practice.finish") : t("practice.next")}</span>
            <ArrowBox />
          </button>
        </div>
      )}

      {failed && <p role="alert">{t("errors.generic")}</p>}

      {attempt && !done && !last && (
        <p>
          <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => void end()}>
            {t("practice.end")}
          </button>
        </p>
      )}

      {attempt && done && result && (
        <section className="quiz-banner passed" aria-labelledby="practice-done-title">
          <h2 id="practice-done-title">{t("practice.doneTitle")}</h2>
          <p>{t("practice.doneScore", { correct: result.correct, total: result.total })}</p>
          {result.pending_answers > 0 && <p className="muted">{t("practice.donePending", { count: result.pending_answers })}</p>}
          <div className="quiz-actions">
            <button type="button" className="btn btn-primary btn-block" disabled={busy} onClick={() => void again()}>
              <span>{t("practice.again")}</span>
              <ArrowBox />
            </button>
            <Link className="btn btn-secondary" to={back}>
              {t("moduleTest.back")}
            </Link>
          </div>
        </section>
      )}
    </div>
  );
}
