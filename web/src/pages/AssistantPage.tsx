import { FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";
import { useLocation } from "react-router-dom";
import AnswerView from "../knowledge/AnswerView";
import type { LessonContext } from "../knowledge/types";
import { useAnswer } from "../knowledge/useAnswer";
import { ArrowBox } from "../ui/marks";

interface Prefill {
  question?: string;
  context?: LessonContext;
}

/**
 * Ask in Latvian, get an answer made of quoted approved passages, each with its document and
 * version, or a refusal (AST-01, AST-02, AST-06, SCN-05). A hosted model is labeled (ADR-0014).
 * Arriving from a lesson test result carries the lesson context for "explain this concept".
 * An administrator can switch the AI off; the lessons keep working (SCN-06).
 */
export default function AssistantPage() {
  const { t } = useTranslation();
  const { ask, busy, failed, result, off } = useAnswer();
  const prefill = (useLocation().state ?? {}) as Prefill;
  const [question, setQuestion] = useState(prefill.question ?? "");
  const [context] = useState<LessonContext | undefined>(prefill.context);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!question.trim() || busy || off) return;
    void ask(question.trim(), context);
  }

  return (
    <>
      <h1>{t("assistant.title")}</h1>
      <div className="ai-intro">
        <p className="muted">{t("assistant.intro")}</p>
      </div>
      {off && (
        <p className="notice warn" role="status">
          {t("assistant.off")}
        </p>
      )}
      {context && (
        <p className="notice" data-testid="assistant-context">
          {t("assistant.fromLesson", { lesson: context.lesson_id, section: context.source.section })}
        </p>
      )}
      <form onSubmit={submit} className="ask">
        <label htmlFor="assistant-question">{t("assistant.question")}</label>
        <textarea
          id="assistant-question"
          rows={3}
          maxLength={1000}
          value={question}
          disabled={off}
          onChange={(event) => setQuestion(event.target.value)}
        />
        <button type="submit" className="btn btn-primary btn-block" disabled={busy || off || !question.trim()}>
          <span>{busy ? t("assistant.asking") : t("assistant.ask")}</span>
          <ArrowBox />
        </button>
      </form>

      <div className="stack-lg" aria-live="polite">
        {failed && <p role="alert">{t("errors.generic")}</p>}
        {result && <AnswerView result={result} />}
      </div>
    </>
  );
}
