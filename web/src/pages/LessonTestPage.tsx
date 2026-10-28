import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router-dom";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import { useCoreGet } from "../auth/useCoreGet";
import AuthImage from "../quiz/AuthImage";
import { pictureUrl } from "../ui/code";
import Icon from "../ui/Icon";
import { ArrowBox } from "../ui/marks";
import QuestionInput, { answerToSend, isAnswered } from "../quiz/QuestionInput";
import type { Answers, Attempt, AttemptResult, MissedPart } from "../quiz/types";

type Refusal = "locked" | "passed" | "missing" | "error";

/**
 * The test at the end of a lesson (LRN-11) with feedback at once (LRN-06). The server picks the
 * questions, grades the answers, and applies rules R1 and R2; this page shows what it sends.
 */
export default function LessonTestPage() {
  const { t, i18n } = useTranslation();
  const { lessonId = "" } = useParams();
  const { post } = useAuth();
  const lang = i18n.language === "en" ? "en" : "lv";
  const [attemptId, setAttemptId] = useState<string | null>(null);
  const [refusal, setRefusal] = useState<Refusal | null>(null);
  const [reload, setReload] = useState(0);

  // Open the test, or pick up the attempt that is already open. Safe to run twice.
  useEffect(() => {
    let live = true;
    setAttemptId(null);
    setRefusal(null);
    post<Attempt>(`/v1/lessons/${encodeURIComponent(lessonId)}/attempts?lang=${lang}`)
      .then((attempt) => live && setAttemptId(attempt.id))
      .catch((error: unknown) => {
        if (!live) return;
        if (error instanceof ApiError && error.status === 409) {
          setRefusal(error.body?.code === "already_passed" ? "passed" : "locked");
        } else if (error instanceof ApiError && error.status === 404) setRefusal("missing");
        else setRefusal("error");
      });
    return () => {
      live = false;
    };
    // The language is read when the attempt loads below, so a switch does not open a new test.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lessonId, post]);

  const attempt = useCoreGet<Attempt>(attemptId ? `/v1/attempts/${attemptId}?lang=${lang}&v=${reload}` : null);

  return (
    <div className="quiz">
      <Link className="back" to={`/lessons/${encodeURIComponent(lessonId)}`}>
        <Icon name="back" size={18} />
        {t("quiz.backToLesson")}
      </Link>
      <h1>
        {t("quiz.title")} <span className="mono faint">{lessonId}</span>
      </h1>
      {refusal && <Refused refusal={refusal} />}
      {!refusal && attempt.state === "loading" && <p className="muted">{t("quiz.starting")}</p>}
      {!refusal && attempt.state === "error" && <p role="alert">{t("errors.generic")}</p>}
      {!refusal && attempt.state === "ready" && (
        <AttemptView
          key={attempt.data.id}
          attempt={attempt.data}
          lang={lang}
          onSubmitted={() => setReload((n) => n + 1)}
          onContinue={(next) => setAttemptId(next)}
        />
      )}
    </div>
  );
}

function Refused({ refusal }: { refusal: Refusal }) {
  const { t } = useTranslation();
  const text = {
    locked: t("quiz.locked"),
    passed: t("quiz.alreadyPassed"),
    missing: t("quiz.notAvailable"),
    error: t("errors.generic"),
  }[refusal];
  return (
    <>
      <p role="alert" className="notice warn">
        {text}
      </p>
      <Link className="btn btn-secondary" to="/learn">
        {t("quiz.progressLink")}
      </Link>
    </>
  );
}

interface ViewProps {
  attempt: Attempt;
  lang: string;
  onSubmitted: () => void;
  onContinue: (attemptId: string) => void;
}

function AttemptView({ attempt, lang, onSubmitted, onContinue }: ViewProps) {
  if (attempt.state === "submitted" && attempt.result) {
    return <ResultView attempt={attempt} result={attempt.result} lang={lang} onContinue={onContinue} />;
  }
  return <QuestionForm attempt={attempt} lang={lang} onSubmitted={onSubmitted} />;
}

function QuestionForm({ attempt, lang, onSubmitted }: Omit<ViewProps, "onContinue">) {
  const { t } = useTranslation();
  const { post } = useAuth();
  const [answers, setAnswers] = useState<Answers>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const allAnswered = attempt.questions.every((q) => isAnswered(q, answers[q.id]));

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!allAnswered || busy) return;
    setBusy(true);
    setError(false);
    const body: Answers = {};
    for (const q of attempt.questions) {
      const answer = answerToSend(q, answers[q.id]);
      if (answer) body[q.id] = answer;
    }
    try {
      await post<AttemptResult>(`/v1/attempts/${attempt.id}/submit?lang=${lang}`, { answers: body });
      onSubmitted();
    } catch {
      setError(true);
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} lang={lang}>
      {attempt.kind === "retry" && (
        <section className="quiz-notice" aria-labelledby="quiz-retry-title">
          <h2 id="quiz-retry-title">{t("quiz.retryTitle")}</h2>
          <p>{t("quiz.retryIntro")}</p>
          {attempt.missed_part && <MissedPartView part={attempt.missed_part} />}
        </section>
      )}
      {attempt.questions.map((question, index) => (
        <fieldset key={question.id} className="quiz-question">
          <legend>
            <span className="muted">{t("quiz.questionOf", { n: index + 1, total: attempt.questions.length })}</span>
            <span className="quiz-text">{question.text}</span>
          </legend>
          {question.type !== "tap_on_picture" && question.image && (
            <AuthImage path={question.image.url} alt="" className="quiz-picture" />
          )}
          <QuestionInput
            question={question}
            answer={answers[question.id]}
            disabled={busy}
            onChange={(answer) => setAnswers((current) => ({ ...current, [question.id]: answer }))}
          />
        </fieldset>
      ))}
      {!allAnswered && <p className="muted">{t("quiz.answerAll")}</p>}
      {error && <p role="alert">{t("quiz.submitError")}</p>}
      <button type="submit" className="btn btn-primary btn-block" disabled={!allAnswered || busy}>
        <span>{busy ? t("quiz.submitting") : t("quiz.submit")}</span>
        <ArrowBox />
      </button>
    </form>
  );
}

function ResultView({
  attempt,
  result,
  lang,
  onContinue,
}: {
  attempt: Attempt;
  result: AttemptResult;
  lang: string;
  onContinue: (attemptId: string) => void;
}) {
  const { t } = useTranslation();
  const heading = useRef<HTMLHeadingElement>(null);
  const textOf = (id: string) => attempt.questions.find((q) => q.id === id)?.text ?? id;

  useEffect(() => {
    heading.current?.focus();
  }, []);

  return (
    <div lang={lang}>
      <section className={`quiz-banner ${result.passed ? "passed" : "failed"}`} aria-labelledby="quiz-result-title">
        <h2 id="quiz-result-title" ref={heading} tabIndex={-1}>
          {result.passed ? t("quiz.resultPassed") : t("quiz.resultFailed")}
        </h2>
        <p>
          {t("quiz.resultScore", {
            correct: result.correct,
            total: result.total,
            percent: result.score_percent,
            mark: result.pass_mark_percent,
          })}
        </p>
        {result.critical_missed > 0 && <p>{t("quiz.criticalMissed")}</p>}
      </section>

      <ol className="quiz-feedback">
        {result.feedback.map((item) => (
          <li
            key={item.question_id}
            className={item.correct ? "right" : "wrong"}
            data-question-id={item.question_id}
            data-lesson-id={item.lesson_id}
            data-blocks={item.blocks.join(" ")}
          >
            <p className="quiz-text">{textOf(item.question_id)}</p>
            <p>
              <strong>{item.correct ? t("quiz.right") : t("quiz.wrong")}</strong>
              {item.critical && <span className="badge badge-crit">{t("quiz.critical")}</span>}
            </p>
            <p>
              <span className="muted">{t("quiz.why")}: </span>
              {item.explanation}
            </p>
            <p className="muted">
              {t("quiz.source")}: {t("lesson.sourceLine", item.source)}
            </p>
            {!item.correct && (
              <p className="muted">
                {t("quiz.covers", {
                  lesson: item.lesson_id,
                  blocks: item.blocks.length
                    ? item.blocks.map((b) => t(BLOCK_KEYS[b])).join(", ")
                    : t("quiz.wholeLessonShort"),
                })}
              </p>
            )}
            {!item.correct && (
              <p>
                <Link
                  className="link-button"
                  to="/assistant"
                  state={{
                    question: t("assistant.explainPrefill", { section: item.source.section }),
                    context: { lesson_id: item.lesson_id, blocks: item.blocks, source: item.source },
                  }}
                >
                  {t("quiz.explain")}
                </Link>
              </p>
            )}
          </li>
        ))}
      </ol>

      {result.passed ? (
        <PassedActions result={result} />
      ) : (
        <>
          {result.missed_part && (
            <section className="quiz-notice" aria-labelledby="quiz-missed-title">
              <h2 id="quiz-missed-title">{t("quiz.readAgain")}</h2>
              <MissedPartView part={result.missed_part} />
            </section>
          )}
          {result.retry && (
            <>
              {result.critical_missed > 0 && <p>{t("quiz.criticalReturn")}</p>}
              {result.retry.pool_too_small && <p role="status">{t("quiz.poolTooSmall")}</p>}
              <button type="button" className="btn btn-primary btn-block" onClick={() => onContinue(result.retry!.attempt.id)}>
                <span>{t("quiz.continue")}</span>
                <ArrowBox />
              </button>
            </>
          )}
        </>
      )}
    </div>
  );
}

function PassedActions({ result }: { result: AttemptResult }) {
  const { t } = useTranslation();
  return (
    <section className="quiz-actions">
      <p>{result.next_lesson ? t("quiz.passedNext") : t("quiz.resultPassedLast")}</p>
      {result.next_lesson && (
        <Link className="btn btn-primary btn-block" to={`/lessons/${encodeURIComponent(result.next_lesson.id)}`}>
          <span>{t("quiz.nextLesson", { title: result.next_lesson.title })}</span>
          <ArrowBox />
        </Link>
      )}
      <Link className="btn btn-secondary" to="/learn">
        {t("quiz.progressLink")}
      </Link>
    </section>
  );
}

const BLOCK_KEYS = {
  key_point: "lesson.keyPoint",
  explanation: "lesson.explanation",
  steps: "lesson.steps",
  picture: "lesson.picture",
  common_mistake: "lesson.commonMistake",
  remember: "lesson.remember",
} as const;

/** The lesson blocks to read again, with the same headings the lesson page uses. */
function MissedPartView({ part }: { part: MissedPart }) {
  const { t } = useTranslation();
  const { blocks } = part;
  return (
    <div className="quiz-missed">
      {part.whole_lesson && <p>{t("quiz.wholeLesson")}</p>}
      {(Object.keys(BLOCK_KEYS) as (keyof typeof BLOCK_KEYS)[]).map((name) => {
        const value = blocks[name];
        if (!value) return null;
        return (
          <section key={name}>
            <h3>{t(BLOCK_KEYS[name])}</h3>
            {typeof value === "string" && <p>{value}</p>}
            {Array.isArray(value) && (
              <ol>
                {value.map((step, i) => (
                  <li key={i}>{step}</li>
                ))}
              </ol>
            )}
            {typeof value === "object" && !Array.isArray(value) && (
              <figure>
                <AuthImage
                  path={pictureUrl(value.path)}
                  alt={value.alt}
                  className="quiz-picture"
                />
                <figcaption>{value.alt}</figcaption>
              </figure>
            )}
          </section>
        );
      })}
    </div>
  );
}
