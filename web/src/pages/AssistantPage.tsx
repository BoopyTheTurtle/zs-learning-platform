import { FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation } from "react-router-dom";
import { ApiError } from "../auth/api";
import { useAuth } from "../auth/AuthContext";
import type { AnswerResult, LessonContext } from "../knowledge/types";

interface Prefill {
  question?: string;
  context?: LessonContext;
}

function pages(start: number | null, end: number | null): string | null {
  if (start === null) return null;
  return end !== null && end !== start ? `${start}–${end}` : String(start);
}

/**
 * Ask in Latvian, get an answer made of quoted approved passages, each with its document and
 * version, or a refusal (AST-01, AST-02, AST-06, SCN-05). A hosted model is labeled (ADR-0014).
 * Arriving from a lesson test result carries the lesson context for "explain this concept".
 */
export default function AssistantPage() {
  const { t, i18n } = useTranslation();
  const { knowledge } = useAuth();
  const prefill = (useLocation().state ?? {}) as Prefill;
  const [question, setQuestion] = useState(prefill.question ?? "");
  const [context] = useState<LessonContext | undefined>(prefill.context);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [result, setResult] = useState<AnswerResult | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!question.trim() || busy) return;
    setBusy(true);
    setFailed(false);
    try {
      const answer = await knowledge<AnswerResult>("/v1/answer", {
        method: "POST",
        body: JSON.stringify({
          question: question.trim(),
          language: i18n.language.startsWith("en") ? "en" : "lv",
          ...(context ? { context } : {}),
        }),
      });
      setResult(answer);
    } catch (error) {
      setResult(null);
      setFailed(!(error instanceof ApiError) || error.status !== 401);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h1>{t("assistant.title")}</h1>
      <p className="muted">{t("assistant.intro")}</p>
      {context && (
        <p className="notice" data-testid="assistant-context">
          {t("assistant.fromLesson", { lesson: context.lesson_id, section: context.source.section })}
        </p>
      )}
      <form onSubmit={submit} className="assistant-form">
        <label htmlFor="assistant-question">{t("assistant.question")}</label>
        <textarea
          id="assistant-question"
          rows={3}
          maxLength={1000}
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
        />
        <button type="submit" disabled={busy || !question.trim()}>
          {busy ? t("assistant.asking") : t("assistant.ask")}
        </button>
      </form>

      <div aria-live="polite">
        {failed && <p role="alert">{t("errors.generic")}</p>}
        {result?.ai?.showcase && (
          <p className="tag showcase" role="note">
            {t("assistant.hosted")}
          </p>
        )}
        {result?.status === "answered" && (
          <section className="assistant-answer" aria-labelledby="assistant-answer-title">
            <h2 id="assistant-answer-title">{t("assistant.answer")}</h2>
            <ol className="citations">
              {result.citations.map((c) => (
                <li key={c.marker} value={c.marker}>
                  <blockquote lang="lv">{c.quote}</blockquote>
                  <p className="muted citation-source">
                    {t("assistant.source", {
                      document: c.document_title,
                      version: c.version_number,
                    })}
                    {pages(c.page_start, c.page_end) &&
                      `, ${t("assistant.page", { pages: pages(c.page_start, c.page_end) })}`}
                    {c.heading_path.length > 0 && ` · ${c.heading_path.join(" › ")}`}
                  </p>
                </li>
              ))}
            </ol>
          </section>
        )}
        {result?.status === "refused" && result.refusal && (
          <section className="assistant-refusal" role="status" data-reason={result.refusal.reason}>
            <h2>{t("assistant.refusedTitle")}</h2>
            <p>{result.refusal.message}</p>
            {result.refusal.pointer && (
              <p>
                <Link to={`/lessons/${result.refusal.pointer.lesson_id}`}>
                  {t("assistant.toLesson", { lesson: result.refusal.pointer.lesson_id })}
                </Link>
              </p>
            )}
          </section>
        )}
      </div>
    </>
  );
}
