import { FormEvent, useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import Feedback from "../moduletest/Feedback";
import QuestionField from "../moduletest/QuestionField";
import { isAnswered } from "../moduletest/types";
import type { Entries, Module, TestAttempt, TestInfo, TestResult } from "../moduletest/types";
import Icon from "../ui/Icon";
import { ArrowBox } from "../ui/marks";
import "../search.css";
import "../moduletest.css";

type Problem = "missing" | "forbidden" | "empty" | "exhausted" | "error";

function problemOf(error: unknown): Problem {
  if (error instanceof ApiError) {
    if (error.status === 404) return "missing";
    if (error.status === 403) return "forbidden";
    if (error.status === 409 && error.body?.code === "attempts_exhausted") return "exhausted";
  }
  return "error";
}

/**
 * The test at the end of a module (LRN-06, LRN-11, LRN-12): every question on one page, then
 * feedback at once with the correct answer, the explanation, and the source page. The server
 * picks the questions, scores them, and decides whether the module is complete; this page shows
 * what it sends. One list rather than one question per screen: a phone scrolls it with one thumb,
 * the learner can answer in any order and change an answer, and the feedback has the same shape.
 */
export default function ModuleTestPage() {
  const { t, i18n } = useTranslation();
  const { moduleId = "" } = useParams();
  const { get, post } = useAuth();
  const lang = i18n.language === "en" ? "en" : "lv";
  const [module, setModule] = useState<Module | null>(null);
  const [test, setTest] = useState<TestInfo | null>(null);
  const [attempt, setAttempt] = useState<TestAttempt | null>(null);
  const [result, setResult] = useState<TestResult | null>(null);
  const [entries, setEntries] = useState<Entries>({});
  const [problem, setProblem] = useState<Problem | null>(null);
  const [busy, setBusy] = useState(false);
  const [submitError, setSubmitError] = useState(false);
  const [retryError, setRetryError] = useState<string | null>(null);

  // Open the test, or pick up the attempt that is already open. Safe to run twice.
  const start = useCallback(
    async (testId: string, language: string) => {
      const next = await post<TestAttempt>(`/v1/tests/${encodeURIComponent(testId)}/attempts?lang=${language}`);
      setAttempt(next);
      setResult(null);
      setEntries({});
      window.scrollTo({ top: 0 });
    },
    [post],
  );

  useEffect(() => {
    let live = true;
    setProblem(null);
    setAttempt(null);
    setResult(null);
    Promise.all([
      get<Module>(`/v1/modules/${encodeURIComponent(moduleId)}`),
      get<TestInfo>(`/v1/modules/${encodeURIComponent(moduleId)}/test`),
    ])
      .then(async ([m, tst]) => {
        if (!live) return;
        setModule(m);
        setTest(tst);
        await start(tst.id, lang);
      })
      .catch((error: unknown) => live && setProblem(problemOf(error)));
    return () => {
      live = false;
    };
    // A language switch must not open another attempt; the effect below reloads the open one.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [get, moduleId, start]);

  // A language switch fetches the same attempt again so the questions change language and the
  // learner's entries stay.
  const attemptId = attempt?.id;
  useEffect(() => {
    if (!attemptId) return;
    let live = true;
    get<TestAttempt>(`/v1/test-attempts/${attemptId}?lang=${lang}`)
      .then((next) => {
        if (!live) return;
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
    } catch {
      setSubmitError(true);
    }
    setBusy(false);
  }

  async function retry() {
    if (!test || busy) return;
    setBusy(true);
    setRetryError(null);
    try {
      await start(test.id, lang);
    } catch (error) {
      setRetryError(problemOf(error) === "exhausted" ? t("moduleTest.exhausted") : t("errors.generic"));
    }
    setBusy(false);
  }

  const title = module ? module.title[lang] : "";
  const done = result !== null;
  const passed = done && (result.module_progress?.status === "completed" || result.passed === true);
  return (
    <div className="quiz module-test">
      <Link className="back" to={module ? `/courses/${module.course_id}` : "/courses"}>
        <Icon name="back" size={18} />
        {t("moduleTest.back")}
      </Link>
      <h1>{t("moduleTest.title")}</h1>
      {title && <p className="muted mt-module">{title}</p>}

      {problem && (
        <p role="alert" className="notice warn">
          {t(`moduleTest.problem.${problem}`)}
        </p>
      )}
      {!problem && !attempt && <p className="muted">{t("quiz.starting")}</p>}

      {attempt && !done && (
        <form onSubmit={submit} lang={lang} className="stack-lg">
          <p className="muted">
            {t("moduleTest.intro", { mark: test?.pass_mark_percent ?? 80 })} {t("moduleTest.attempt", { n: attempt.number })}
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

      {attempt && result && module && (
        <div lang={lang} className="stack-lg">
          <Feedback result={result} questions={attempt.questions} versionId={module.version_id} />
          <section className="quiz-actions" aria-label={t("moduleTest.next")}>
            {retryError && <p role="alert">{retryError}</p>}
            <button
              type="button"
              className={passed ? "btn btn-secondary btn-block" : "btn btn-primary btn-block"}
              disabled={busy}
              onClick={() => void retry()}
            >
              <span>{passed ? t("moduleTest.again") : t("moduleTest.retry")}</span>
              <ArrowBox />
            </button>
            <Link className="btn btn-secondary" to={`/courses/${module.course_id}`}>
              {t("moduleTest.back")}
            </Link>
          </section>
        </div>
      )}
    </div>
  );
}
