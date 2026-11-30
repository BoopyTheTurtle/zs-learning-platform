import { FormEvent, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import { useCoreGet } from "../auth/useCoreGet";
import type { Course, CourseProgress } from "../courses/types";
import FinalTestStatus, { lastAttemptOpen } from "../finaltest/FinalTestStatus";
import Feedback from "../moduletest/Feedback";
import QuestionField from "../moduletest/QuestionField";
import { isAnswered } from "../moduletest/types";
import type { Entries, TestAttempt, TestInfo, TestResult } from "../moduletest/types";
import Icon from "../ui/Icon";
import { ArrowBox } from "../ui/marks";
import { localized } from "../ui/code";
import "../search.css";
import "../moduletest.css";

type Problem = "none" | "missing" | "forbidden" | "locked" | "exhausted" | "error";

function problemOf(error: unknown): Problem {
  if (error instanceof ApiError) {
    if (error.status === 404) return "missing";
    if (error.status === 403) return "forbidden";
    if (error.status === 409 && error.body?.code === "modules_incomplete") return "locked";
    if (error.status === 409 && error.body?.code === "attempts_exhausted") return "exhausted";
  }
  return "error";
}

/**
 * The final test of a course for a learner (LRN-09), taken with the module test's question fields
 * and feedback. Unlike a module test it opens no attempt on its own: attempts are limited, so the
 * page first says where the learner stands and starts (or resumes) an attempt on a click
 * (POST /v1/tests/{id}/attempts). Core picks the questions, scores them, and keeps the limit; a
 * refusal from core is the last word. Passing completes the course by rule; an instructor confirms
 * competence (LRN-13).
 */
export default function FinalTestPage() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language === "en" ? "en" : "lv";
  const { courseId = "" } = useParams();
  const { get, post } = useAuth();
  const course = useCoreGet<Course>(`/v1/courses/${encodeURIComponent(courseId)}`);
  const progress = useCoreGet<CourseProgress>(`/v1/courses/${encodeURIComponent(courseId)}/progress`);
  const testId = course.state === "ready" ? course.data.final_test_id : null;
  const test = useCoreGet<TestInfo>(testId ? `/v1/tests/${encodeURIComponent(testId)}` : null);
  const passMark = testId && test.state === "ready" ? test.data.pass_mark_percent : null;

  const [attempt, setAttempt] = useState<TestAttempt | null>(null);
  const [result, setResult] = useState<TestResult | null>(null);
  const [entries, setEntries] = useState<Entries>({});
  const [busy, setBusy] = useState(false);
  const [startProblem, setStartProblem] = useState<Problem | null>(null);
  const [submitError, setSubmitError] = useState(false);
  const shownLang = useRef(lang);

  async function start() {
    if (!testId || busy) return;
    setBusy(true);
    setStartProblem(null);
    try {
      const next = await post<TestAttempt>(`/v1/tests/${encodeURIComponent(testId)}/attempts?lang=${lang}`);
      shownLang.current = lang;
      setAttempt(next);
      setResult(next.result ?? null);
      setEntries({});
      window.scrollTo({ top: 0 });
    } catch (error) {
      setStartProblem(problemOf(error));
    }
    setBusy(false);
  }

  // A language switch fetches the same attempt again, so the questions change language and the
  // learner's entries stay.
  const attemptId = attempt?.id;
  useEffect(() => {
    if (!attemptId || shownLang.current === lang) return;
    let live = true;
    get<TestAttempt>(`/v1/test-attempts/${attemptId}?lang=${lang}`)
      .then((next) => {
        if (!live) return;
        shownLang.current = lang;
        setAttempt(next);
        if (next.result) setResult(next.result);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [get, attemptId, lang]);

  const answered = attempt ? attempt.questions.filter((q) => isAnswered(entries[q.id])).length : 0;
  const complete = attempt !== null && answered === attempt.questions.length;

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!attempt || !complete || busy) return;
    setBusy(true);
    setSubmitError(false);
    const answers = attempt.questions.map((q) => ({ question_id: q.id, ...entries[q.id] }));
    try {
      setResult(await post<TestResult>(`/v1/test-attempts/${attempt.id}/submit?lang=${lang}`, { answers }));
      window.scrollTo({ top: 0 });
    } catch {
      setSubmitError(true);
    }
    setBusy(false);
  }

  const back = (
    <Link className="back" to={courseId ? `/courses/${courseId}` : "/courses"}>
      <Icon name="back" size={18} />
      {t("finalTest.back")}
    </Link>
  );
  const backButton = (
    <Link className="btn btn-secondary" to={`/courses/${courseId}`}>
      {t("finalTest.back")}
    </Link>
  );

  const loadProblem: Problem | null =
    course.state === "error" ? (course.status === 404 ? "missing" : "error") : course.state === "ready" && !testId ? "none" : null;
  const final = progress.state === "ready" ? progress.data.final_test : null;
  // Core's answer to a start outranks the state the page loaded earlier.
  const refused = startProblem === "locked" || startProblem === "exhausted" || startProblem === "forbidden";
  const mayStart = !refused && (progress.state === "error" || (progress.state === "ready" && (!final || final.state === "open")));
  const failed = result !== null && result.status === "final" && result.passed !== true;

  return (
    <div className="quiz module-test">
      {back}
      <h1>{t("finalTest.title")}</h1>
      {course.state === "ready" && <p className="muted mt-module">{localized(course.data.title, lang)}</p>}

      {course.state === "loading" && <p className="muted">{t("common.loading")}</p>}
      {loadProblem && (
        <>
          <p role="alert" className="notice warn">
            {t(`finalTest.problem.${loadProblem}`)}
          </p>
          <p>{backButton}</p>
        </>
      )}

      {course.state === "ready" && testId && !attempt && (
        <section className="stack" aria-label={t("finalTest.title")}>
          {progress.state === "loading" && <p className="muted">{t("common.loading")}</p>}
          {progress.state === "error" && <p className="small error">{t("finalTest.stateError")}</p>}
          {progress.state === "ready" && final && <FinalTestStatus progress={progress.data} final={final} passMark={passMark} />}
          {startProblem && (
            <p role="alert" className="notice warn">
              {t(`finalTest.problem.${startProblem}`)}
            </p>
          )}
          {mayStart && (
            <>
              {!(final && lastAttemptOpen(final)) && <p className="muted small">{t("finalTest.startNote")}</p>}
              <button type="button" className="btn btn-primary btn-block" disabled={busy} onClick={() => void start()}>
                <span>{busy ? t("finalTest.starting") : final && lastAttemptOpen(final) ? t("finalTest.resume") : t("finalTest.start")}</span>
                <ArrowBox />
              </button>
            </>
          )}
          <p>{backButton}</p>
        </section>
      )}

      {attempt && !result && (
        <form onSubmit={submit} lang={lang} className="stack-lg">
          <p className="muted">
            {t("finalTest.intro", { mark: passMark ?? 80 })} {t("finalTest.attempt", { n: attempt.number })}
          </p>
          {attempt.questions.map((question, index) => (
            <QuestionField
              key={question.id}
              question={question}
              index={index}
              total={attempt.questions.length}
              entry={entries[question.id]}
              disabled={busy}
              onChange={(entry) => setEntries((current) => ({ ...current, [question.id]: entry }))}
            />
          ))}
          <p className="muted" aria-live="polite">
            {complete ? t("moduleTest.ready") : t("moduleTest.progress", { done: answered, total: attempt.questions.length })}
          </p>
          {submitError && <p role="alert">{t("quiz.submitError")}</p>}
          <button type="submit" className="btn btn-primary btn-block" disabled={!complete || busy}>
            <span>{busy ? t("quiz.submitting") : t("quiz.submit")}</span>
            <ArrowBox />
          </button>
        </form>
      )}

      {attempt && result && (
        <div lang={lang} className="stack-lg">
          <Feedback result={result} questions={attempt.questions} versionId="" kind="final" />
          <section className="quiz-actions" aria-label={t("moduleTest.next")}>
            {result.status === "awaiting_review" && <p className="muted">{t("finalTest.waitingBack")}</p>}
            {startProblem && (
              <p role="alert" className="notice warn">
                {t(`finalTest.problem.${startProblem}`)}
              </p>
            )}
            {failed && attempt.attempts_left === 0 && (
              <>
                <p>{t("finalTest.exhausted")}</p>
                <p className="notice">{t("finalTest.askInstructor")}</p>
              </>
            )}
            {failed && attempt.attempts_left !== 0 && !refused && (
              <>
                {attempt.attempts_left !== null && <p className="muted">{t("finalTest.attemptsLeftAfter", { left: attempt.attempts_left })}</p>}
                <button type="button" className="btn btn-primary btn-block" disabled={busy} onClick={() => void start()}>
                  <span>{t("finalTest.retry")}</span>
                  <ArrowBox />
                </button>
              </>
            )}
            {backButton}
          </section>
        </div>
      )}
    </div>
  );
}
