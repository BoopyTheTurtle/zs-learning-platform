import { FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";
import AnswerView from "../knowledge/AnswerView";
import { useAnswer } from "../knowledge/useAnswer";
import { ArrowBox } from "../ui/marks";

/**
 * Ask in Latvian, get an answer made of quoted approved passages, each with its document and
 * version, or a refusal (AST-01, AST-02, AST-06, SCN-05). A hosted model is labeled (ADR-0014).
 * An administrator can switch the AI off; the courses keep working (SCN-06).
 */
export default function AssistantPage() {
  const { t } = useTranslation();
  const { ask, busy, failed, result, off } = useAnswer();
  const [question, setQuestion] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!question.trim() || busy || off) return;
    void ask(question.trim());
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
